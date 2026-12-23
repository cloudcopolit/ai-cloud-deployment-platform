package agent

import (
	"context"
	"errors"
	"io"
	"log/slog"
	"math/rand/v2"
	"net/http"
	"reflect"
	"sync/atomic"
	"time"
)

const (
	stillThere   = 10 * time.Second // between signs of life while something is done
	factsAgain   = time.Hour        // also when nothing changed
	shortestWait = 2 * time.Second
	longestWait  = 2 * time.Minute
	tellFor      = time.Hour // how long the end of an order is worth repeating
	lookAtBackup = 10 * time.Minute
)

// Agent is the program that stays.
type Agent struct {
	host    *Host
	id      *Identity
	link    *Link
	log     *slog.Logger
	sent    Facts
	sentAt  time.Time
	lastSaw time.Time             // backups
	state   atomic.Pointer[State] // what CloudPilot has not heard yet
}

// New is the agent of this machine.
func New(host *Host, id *Identity, version string, log *slog.Logger) *Agent {
	return &Agent{host: host, id: id, link: NewLink(id, version), log: log}
}

// Run asks for work until the context ends. CloudPilot says when to come back; while it cannot
// be reached, the agent waits longer every time, and what runs here goes on running.
func (a *Agent) Run(ctx context.Context) error {
	failures := 0
	for {
		seconds, err := a.once(ctx)
		if ctx.Err() != nil {
			return nil
		}
		wait := max(shortestWait, min(time.Duration(seconds)*time.Second, longestWait))
		if err == nil {
			failures = 0
		} else {
			wait = min(shortestWait<<min(failures, 10), longestWait)
			failures++
			a.log.Warn("no contact with CloudPilot", "error", err, "again_in", wait.String())
		}
		// not all servers at the same moment, above all after CloudPilot was away
		if a.host.pause(ctx, wait+rand.N(wait/4)) != nil {
			return nil
		}
	}
}

// once looks after backups, says hello and does at most one piece of work.
func (a *Agent) once(ctx context.Context) (int, error) {
	if a.host.now().Sub(a.lastSaw) > lookAtBackup {
		a.lastSaw = a.host.now()
		for app, err := range a.host.dailyBackups(ctx) {
			a.log.Error("the daily backup failed", "app", app, "error", err)
		}
	}
	facts := a.news(ctx)
	state := a.state.Swap(nil)
	answer, err := a.link.work(ctx, facts, state)
	if err != nil {
		a.state.CompareAndSwap(nil, state) // unless there is newer news
		return 0, err
	}
	if facts != nil {
		a.sent, a.sentAt = *facts, a.host.now()
	}
	a.reply(ctx, answer.Questions)
	if answer.Handover != nil { // before the order, which may be signed with the next key only
		if err := a.host.follow(a.id, *answer.Handover); err != nil {
			a.log.Error("the key of CloudPilot was not changed", "error", err)
		} else {
			a.log.Info("CloudPilot has a new key", "trusts", a.id.trusts())
		}
	}
	if answer.Order != nil {
		a.carryOut(ctx, *answer.Order)
	}
	return answer.Seconds, nil
}

// Watch remembers once a minute how everything is doing, for the charts. It needs nobody's order.
func (a *Agent) Watch(ctx context.Context) {
	(&watcher{host: a.host, tell: a.log.Info}).run(ctx, func(state *State) { a.state.Store(state) })
}

// reply answers questions next to everything else: somebody waits for them.
func (a *Agent) reply(ctx context.Context, questions []Question) {
	for _, q := range questions {
		go func() {
			if err := a.link.answer(ctx, q.ID, a.host.answer(ctx, q)); err != nil {
				a.log.Warn("an answer did not arrive", "kind", q.Kind, "error", err)
			}
		}()
	}
}

// news returns the facts if they changed or are old. The free disk space always changes a bit.
func (a *Agent) news(ctx context.Context) *Facts {
	now := a.host.facts(ctx)
	before := a.sent
	if diff := now.DiskFreeGB - before.DiskFreeGB; diff > -1 && diff < 1 {
		before.DiskFreeGB = now.DiskFreeGB
	}
	if reflect.DeepEqual(now, before) && a.host.now().Sub(a.sentAt) < factsAgain {
		return nil
	}
	return &now
}

// carryOut checks an order and does it. Whatever happens, CloudPilot hears how it ended.
func (a *Agent) carryOut(ctx context.Context, sent Signed) {
	order, err := readOrder(a.id, sent, a.host.now(), a.host.wasDone)
	if err != nil {
		a.log.Error("an order was refused", "error", err)
		if order != nil && order.ID != "" { // signed, but not to be done
			a.tellEnd(ctx, order.ID, Outcome{Code: "ORDER_REFUSED", Message: err.Error()})
		}
		return
	}
	// noted before it starts: an order is never done twice, not even after a crash
	if err := a.host.noteDone(order.ID, a.host.now()); err != nil {
		a.tellEnd(ctx, order.ID, Outcome{Code: "SERVER_FAILED", Message: err.Error()})
		return
	}
	a.log.Info("order", "kind", order.Kind, "id", order.ID)
	alive := a.signsOfLife(ctx, order.ID)
	a.host.busy.Lock()
	outcome := a.do(ctx, order)
	a.host.busy.Unlock()
	alive()
	a.log.Info("order ended", "id", order.ID, "ok", outcome.OK, "message", outcome.Message)
	a.tellEnd(ctx, order.ID, outcome)
}

func (a *Agent) do(ctx context.Context, order *Order) Outcome {
	tell := func(step StepReport) {
		questions, err := a.link.report(ctx, order.ID, step)
		a.reply(ctx, questions)
		if err != nil {
			a.log.Warn("a step could not be reported", "step", step.Step, "error", err)
		}
	}
	if order.Kind == "DESTROY" {
		return a.host.destroy(ctx, order.App, order.FinalBackup, tell)
	}
	secrets := map[string]string{}
	var err error
	if order.Plan.isMain(a.id.ServerID) { // another server gets the values from the main one
		secrets, err = a.id.openAll(order.Plan.Secrets, order.SealContext)
	}
	if err != nil {
		tell(StepReport{Step: "APPLY", Status: "FAILED", Message: err.Error()})
		return Outcome{Code: "SECRET_UNREADABLE", Message: err.Error()}
	}
	d := &deployment{
		Host: a.host, id: a.id, plan: order.Plan, secrets: secrets, tell: tell,
		fetch: func(ctx context.Context) (io.ReadCloser, error) { return a.link.source(ctx, order.ID) },
	}
	things, err := d.deploy(ctx)
	if err != nil {
		code := "SERVER_FAILED"
		var known *problem
		if errors.As(err, &known) {
			code = known.code
		}
		return Outcome{Code: code, Message: limit(err.Error(), 1500)}
	}
	return Outcome{OK: true, Resources: things}
}

func (a *Agent) signsOfLife(ctx context.Context, order string) (stop func()) {
	ctx, cancel := context.WithCancel(ctx)
	ended := make(chan struct{})
	go func() {
		defer close(ended)
		for a.host.pause(ctx, stillThere) == nil {
			questions, _ := a.link.report(ctx, order)
			a.reply(ctx, questions)
		}
	}()
	return func() { cancel(); <-ended }
}

// tellEnd repeats the end of an order until CloudPilot has it or does not want it any more.
func (a *Agent) tellEnd(ctx context.Context, order string, outcome Outcome) {
	wait := shortestWait
	until := a.host.now().Add(tellFor)
	for a.host.now().Before(until) {
		err := a.link.finish(ctx, order, outcome)
		var refused *Refused
		if err == nil {
			return
		}
		if errors.As(err, &refused) && refused.Status < http.StatusInternalServerError && refused.Status != http.StatusTooManyRequests {
			a.log.Warn("CloudPilot did not take the end of an order", "error", err)
			return
		}
		if a.host.pause(ctx, wait) != nil {
			return
		}
		wait = min(wait*2, longestWait)
	}
}

// ───────────────────────── orders that were done ─────────────────────────

func (h *Host) doneFile() string { return h.path("orders.json") }

func (h *Host) wasDone(id string) bool {
	done := map[string]time.Time{}
	// a file that cannot be read says nothing about what was done: do nothing then
	if err := readJSON(h.doneFile(), &done); err != nil {
		return !isMissing(err)
	}
	_, found := done[id]
	return found
}

// noteDone keeps the ids for a day; an order is only valid for an hour.
func (h *Host) noteDone(id string, at time.Time) error {
	done := map[string]time.Time{}
	if err := readJSON(h.doneFile(), &done); err != nil && !isMissing(err) {
		return err
	}
	for old, when := range done {
		if at.Sub(when) > 24*time.Hour {
			delete(done, old)
		}
	}
	done[id] = at
	return writeJSON(h.doneFile(), done)
}
