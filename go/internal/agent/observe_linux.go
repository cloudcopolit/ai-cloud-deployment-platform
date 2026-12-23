package agent

import (
	"bufio"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

const (
	lookEvery   = time.Minute
	answerIn    = 30 * time.Second
	historyDays = 8 // the longest chart shows seven
)

// answer reads what a question asks for. It never fails: the answer says what went wrong.
func (h *Host) answer(ctx context.Context, q Question) Answer {
	ctx, cancel := context.WithTimeout(ctx, answerIn)
	defer cancel()
	if !appName.MatchString(q.Ask.App) {
		return Answer{Error: "this is not an application of CloudPilot"}
	}
	var found Answer
	var err error
	switch q.Kind {
	case "LOGS":
		found.Logs, err = h.logs(ctx, q)
	case "METRICS":
		found.Metrics, err = h.metrics(q)
	default:
		err = errors.New("this agent is too old for the question; update it")
	}
	if err != nil {
		return Answer{Error: limit(err.Error(), 300)}
	}
	return found
}

func (h *Host) logs(ctx context.Context, q Question) (*Logs, error) {
	most := min(max(q.Ask.Limit, 1), mostLines)
	filters := []string{"ps", "--all", "--no-trunc", "--filter", "label=" + labelApp + "=" + q.Ask.App}
	if q.Ask.Service != "" {
		filters = append(filters, "--filter", "label="+labelService+"="+q.Ask.Service)
	}
	// stopped ones too: why something ended is the most common question
	list, err := h.docker(ctx, append(filters, "--format", `{{.ID}} {{.Label "`+labelService+`"}}`)...)
	if err != nil {
		return nil, err
	}
	var kept []*keeper
	for _, line := range strings.Split(list, "\n") {
		id, service, ok := strings.Cut(line, " ")
		if !ok || service == "" {
			continue
		}
		k := &keeper{service: service, copy: limit(id, 8), search: strings.ToLower(q.Ask.Search), limit: most}
		err := h.run(ctx, nil, k, "docker", "logs", "--timestamps",
			"--since", q.Ask.Since.UTC().Format(time.RFC3339), "--until", q.Ask.Until.UTC().Format(time.RFC3339Nano), id)
		if err != nil && ctx.Err() != nil {
			return nil, errors.New("there are too many lines to search in time; choose a shorter span")
		}
		kept = append(kept, k)
	}
	return newest(kept, most), nil
}

// ───────────────────────── numbers ─────────────────────────

func (h *Host) historyFile(day time.Time) string {
	return h.path("history", day.UTC().Format("2006-01-02")+".jsonl")
}

func (h *Host) metrics(q Question) (*Metrics, error) {
	step, ok := steps[q.Ask.Hours]
	if !ok {
		return nil, fmt.Errorf("no chart shows %d hours", q.Ask.Hours)
	}
	from := h.now().Add(-time.Duration(q.Ask.Hours) * time.Hour)
	var found []sample
	for day := from; !day.After(h.now().Add(24 * time.Hour)); day = day.Add(24 * time.Hour) {
		file, err := os.Open(h.historyFile(day))
		if err != nil {
			continue
		}
		lines := bufio.NewScanner(file)
		lines.Buffer(nil, 1<<20)
		for lines.Scan() {
			var s sample
			// a line that was cut off by a power failure is left out
			if json.Unmarshal(lines.Bytes(), &s) == nil && s.At.After(from) {
				found = append(found, s)
			}
		}
		_ = file.Close()
	}
	return chart(found, q.Ask.App, step), nil
}

// watcher looks at everything once a minute and remembers what it needs for the next look.
type watcher struct {
	host       *Host
	busy, idle uint64
	read       map[string]mark // access logs of the proxy
	recent     []sample
	scaled     map[string]time.Time // when the number of copies was changed last
	tell       func(what string, about ...any)
}

type mark struct {
	file os.FileInfo
	at   int64
}

func (w *watcher) run(ctx context.Context, tell func(*State)) {
	_, _ = w.look(ctx) // the first one only learns where the counters stand
	for w.host.pause(ctx, lookEvery) == nil {
		s, err := w.look(ctx)
		if err != nil {
			continue
		}
		_ = w.host.remember(s)
		w.recent = append(w.recent, s)
		w.recent = w.recent[max(0, len(w.recent)-calmFor):]
		w.scale(ctx)
		if state := summarize(w.recent[max(0, len(w.recent)-stateMinutes):]); state != nil {
			tell(state)
		}
	}
}

func (w *watcher) look(ctx context.Context) (sample, error) {
	h := w.host
	s := sample{At: h.now().UTC().Truncate(time.Second), Server: w.server(), Apps: map[string]appSample{}}
	// stopped ones too: that something should run and does not is what matters most
	ids, err := h.lines(ctx, "ps", "--all", "--quiet", "--no-trunc", "--filter", "label="+labelApp)
	if err != nil || len(ids) == 0 {
		return s, err
	}
	details, err := h.docker(ctx, append([]string{"inspect", "--format",
		`{{.Id}} {{.HostConfig.NanoCpus}} {{.State.Status}} {{.HostConfig.RestartPolicy.Name}} ` +
			`{{index .Config.Labels "` + labelApp + `"}} {{index .Config.Labels "` + labelService + `"}}`}, ids...)...)
	if err != nil {
		return s, err
	}
	numbers, err := h.docker(ctx, "stats", "--no-stream", "--no-trunc", "--format", "{{.ID}} {{.CPUPerc}} {{.MemPerc}}")
	if err != nil {
		return s, err
	}
	used := map[string][2]float64{}
	for _, line := range strings.Split(numbers, "\n") {
		if f := strings.Fields(line); len(f) == 3 {
			used[f[0]] = [2]float64{percent(f[1]), percent(f[2])}
		}
	}
	for _, line := range strings.Split(details, "\n") {
		f := strings.Fields(line)
		// a command before a release runs once and is not kept alive
		if len(f) != 6 || f[3] != "unless-stopped" {
			continue
		}
		app, service := f[4], f[5]
		if _, ok := s.Apps[app]; !ok {
			s.Apps[app] = appSample{Services: map[string]usage{}}
		}
		// Docker counts one processor as 100%; what matters is how much of its share is used
		share, _ := strconv.ParseFloat(f[1], 64)
		if share /= 1e9; share <= 0 {
			share = float64(max(h.facts(ctx).CPUs, 1))
		}
		u := s.Apps[app].Services[service]
		u.Wanted++
		if f[2] == "running" {
			n := float64(u.Copies)
			u.CPU = (u.CPU*n + used[f[0]][0]/share) / (n + 1)
			u.Memory = (u.Memory*n + used[f[0]][1]) / (n + 1)
			u.Copies++
		}
		s.Apps[app].Services[service] = u
	}
	for app, a := range s.Apps {
		a.Requests, a.Errors, a.P95 = visits(w.newVisits(app))
		s.Apps[app] = a
	}
	return s, nil
}

// server is the machine itself, from /proc.
func (w *watcher) server() usage {
	var u usage
	if raw, err := os.ReadFile(filepath.Join(w.host.root, "proc/stat")); err == nil {
		line, _, _ := strings.Cut(string(raw), "\n")
		var all, idle uint64
		for i, field := range strings.Fields(line)[1:] {
			value, _ := strconv.ParseUint(field, 10, 64)
			if i < 8 { // guests are counted in "user" already
				all += value
			}
			if i == 3 || i == 4 { // idle, and waiting for the disk
				idle += value
			}
		}
		busy := all - idle
		if before := w.busy + w.idle; before > 0 && busy+idle > before {
			u.CPU = round(100 * float64(busy-w.busy) / float64(busy+idle-before))
		}
		w.busy, w.idle = busy, idle
	}
	if raw, err := os.ReadFile(filepath.Join(w.host.root, "proc/meminfo")); err == nil {
		values := map[string]float64{}
		for _, line := range strings.Split(string(raw), "\n") {
			if f := strings.Fields(line); len(f) > 1 {
				values[f[0]], _ = strconv.ParseFloat(f[1], 64)
			}
		}
		if total := values["MemTotal:"]; total > 0 {
			u.Memory = round(100 * (total - values["MemAvailable:"]) / total)
		}
	}
	if total, free := disk(w.host.root); total > 0 {
		u.Disk = round(100 * (total - free) / total)
	}
	return u
}

func (h *Host) accessLog(app string) string { return h.path("proxy", "access", app+".log") }

// newVisits is what the proxy wrote about an application since the last look.
func (w *watcher) newVisits(app string) []byte {
	if w.read == nil {
		w.read = map[string]mark{}
	}
	before, known := w.read[app]
	file, err := os.Open(w.host.accessLog(app))
	if err != nil {
		return nil
	}
	defer file.Close()
	info, err := file.Stat()
	if err != nil {
		return nil
	}
	from := before.at
	if known && !os.SameFile(before.file, info) || info.Size() < from {
		from = 0 // the proxy began a new file
	}
	if !known {
		from = info.Size()
	}
	const most = 32 << 20
	raw, err := io.ReadAll(io.NewSectionReader(file, from, most))
	if err != nil {
		return nil
	}
	whole := len(raw)
	for whole > 0 && raw[whole-1] != '\n' { // the last line may not be complete yet
		whole--
	}
	w.read[app] = mark{file: info, at: from + int64(whole)}
	return raw[:whole]
}

func (h *Host) remember(s sample) error {
	if err := os.MkdirAll(h.path("history"), 0o700); err != nil {
		return err
	}
	old := h.historyFile(h.now().Add(-historyDays * 24 * time.Hour))
	if days, err := filepath.Glob(h.path("history", "*.jsonl")); err == nil {
		for _, day := range days {
			if day < old {
				_ = os.Remove(day)
			}
		}
	}
	line, err := json.Marshal(s)
	if err != nil {
		return err
	}
	file, err := os.OpenFile(h.historyFile(h.now()), os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0o600)
	if err != nil {
		return err
	}
	defer file.Close()
	_, err = file.Write(append(line, '\n'))
	return err
}
