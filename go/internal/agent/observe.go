package agent

import (
	"cmp"
	"encoding/json"
	"math"
	"slices"
	"strconv"
	"strings"
	"time"
)

// Somebody wants to see what an application says or how it is doing. Reading changes nothing, so
// a question carries no signature; it is answered only for applications that CloudPilot runs here,
// and with nothing else of this server. The shapes are those of backend/app/modules/observe.

const (
	mostLines   = 500
	longestLine = 2000
	mostPoints  = 400
)

// Question comes with the answer to a look for work.
type Question struct {
	ID   string `json:"id"`
	Kind string `json:"kind"`
	Ask  struct {
		App     string    `json:"app"`
		Service string    `json:"service"`
		Since   time.Time `json:"since"`
		Until   time.Time `json:"until"`
		Search  string    `json:"search"`
		Limit   int       `json:"limit"`
		Hours   int       `json:"hours"`
	} `json:"question"`
}

// Answer is what this server found, or why it could not look.
type Answer struct {
	Logs    *Logs    `json:"logs,omitempty"`
	Metrics *Metrics `json:"metrics,omitempty"`
	Error   string   `json:"error,omitempty"`
}

// LogLine is one line an application wrote.
type LogLine struct {
	At      time.Time `json:"at"`
	Service string    `json:"service"`
	Copy    string    `json:"copy_id"`
	Text    string    `json:"text"`
}

// Logs are the newest lines of a span, oldest first.
type Logs struct {
	Lines []LogLine `json:"lines"`
	More  bool      `json:"more"`
}

// keeper takes the output of `docker logs --timestamps` and keeps the newest lines that match.
type keeper struct {
	service, copy, search string
	limit                 int
	rest                  []byte
	lines                 []LogLine
	dropped               bool
}

func (k *keeper) Write(p []byte) (int, error) {
	k.rest = append(k.rest, p...)
	for {
		end := slices.Index(k.rest, '\n')
		if end < 0 {
			if len(k.rest) > 1<<20 { // a line without an end
				k.take(string(k.rest))
				k.rest = nil
			}
			return len(p), nil
		}
		k.take(string(k.rest[:end]))
		k.rest = k.rest[end+1:]
	}
}

func (k *keeper) take(line string) {
	at, text, _ := strings.Cut(strings.TrimRight(line, "\r"), " ")
	when, err := time.Parse(time.RFC3339Nano, at)
	if err != nil || (k.search != "" && !strings.Contains(strings.ToLower(text), k.search)) {
		return
	}
	k.lines = append(k.lines, LogLine{At: when, Service: k.service, Copy: k.copy, Text: clean(text)})
	if len(k.lines) >= 2*k.limit { // now and then, not for every line
		k.lines = append([]LogLine(nil), k.lines[len(k.lines)-k.limit:]...)
		k.dropped = true
	}
}

// clean takes out colours and what is not text, so that every line can be sent and shown.
func clean(text string) string {
	var b strings.Builder
	inside := false
	for _, r := range strings.ToValidUTF8(limit(text, 4*longestLine), "?") {
		switch {
		case r == 0x1b:
			inside = true
		case inside:
			inside = (r < '@' || r > '~') || r == '['
		case r == '\t' || r >= ' ' && r != 0x7f:
			b.WriteRune(r)
		}
	}
	runes := []rune(b.String())
	return string(runes[:min(len(runes), longestLine)])
}

func newest(kept []*keeper, most int) *Logs {
	found := &Logs{Lines: []LogLine{}}
	for _, k := range kept {
		found.Lines = append(found.Lines, k.lines...)
		found.More = found.More || k.dropped
	}
	slices.SortStableFunc(found.Lines, func(a, b LogLine) int { return a.At.Compare(b.At) })
	if extra := len(found.Lines) - most; extra > 0 {
		found.Lines, found.More = found.Lines[extra:], true
	}
	return found
}

// ───────────────────────── numbers ─────────────────────────

// sample is how everything here was doing in one minute.
type sample struct {
	At     time.Time            `json:"at"`
	Server usage                `json:"server"`
	Apps   map[string]appSample `json:"apps,omitempty"`
}

type appSample struct {
	Services map[string]usage `json:"services"`
	Requests int              `json:"requests"`
	Errors   int              `json:"errors"`
	P95      float64          `json:"p95"` // milliseconds
}

type usage struct {
	CPU    float64 `json:"cpu"`    // percent of what it may use
	Memory float64 `json:"memory"` // percent of what it may use
	Disk   float64 `json:"disk,omitempty"`
	Copies int     `json:"copies,omitempty"`
	Wanted int     `json:"wanted,omitempty"` // copies that should run
}

// State is how everything did in the last minutes. CloudPilot compares it with what the customer
// wants to hear about.
type State struct {
	Server Doing               `json:"server"`
	Apps   map[string]AppDoing `json:"apps"`
}

// AppDoing is one application.
type AppDoing struct {
	Services map[string]Doing `json:"services"`
	Requests int              `json:"requests"`
	Errors   int              `json:"errors"`
}

// Doing are averages, except for what is about the present.
type Doing struct {
	CPU    float64 `json:"cpu"`
	Memory float64 `json:"memory"`
	Disk   float64 `json:"disk"` // now
	Down   int     `json:"down"` // minutes in which fewer copies ran than should
}

const (
	stateMinutes = 5
	fewest       = 3 // one busy minute is no news
)

// summarize looks at the newest minutes; nil while there are too few.
func summarize(minutes []sample) *State {
	if len(minutes) < fewest {
		return nil
	}
	n, newest := float64(len(minutes)), minutes[len(minutes)-1]
	state := &State{Server: Doing{Disk: newest.Server.Disk}, Apps: map[string]AppDoing{}}
	for _, minute := range minutes {
		state.Server.CPU += minute.Server.CPU / n
		state.Server.Memory += minute.Server.Memory / n
	}
	state.Server.CPU, state.Server.Memory = round(state.Server.CPU), round(state.Server.Memory)
	for app, now := range newest.Apps {
		sum := AppDoing{Services: map[string]Doing{}}
		for service := range now.Services {
			var d Doing
			seen := 0.0
			for _, minute := range minutes {
				used, ok := minute.Apps[app].Services[service]
				if !ok {
					continue
				}
				seen++
				d.CPU, d.Memory = d.CPU+used.CPU, d.Memory+used.Memory
				if used.Copies < used.Wanted {
					d.Down++
				}
			}
			d.CPU, d.Memory = round(d.CPU/seen), round(d.Memory/seen)
			sum.Services[service] = d
		}
		for _, minute := range minutes {
			sum.Requests += minute.Apps[app].Requests
			sum.Errors += minute.Apps[app].Errors
		}
		state.Apps[app] = sum
	}
	return state
}

// Point is a moment and a value.
type Point struct {
	At    time.Time
	Value float64
}

// MarshalJSON writes a point as a pair.
func (p Point) MarshalJSON() ([]byte, error) { return json.Marshal([]any{p.At, p.Value}) }

// Series is one line of a chart.
type Series struct {
	Name   string  `json:"name"`
	Of     string  `json:"of"`
	Unit   string  `json:"unit"`
	Points []Point `json:"points"`
}

// Metrics are the charts of one application.
type Metrics struct {
	StepS  int      `json:"step_s"`
	Series []Series `json:"series"`
}

var steps = map[int]time.Duration{ // as in cloudwatch.py
	1: time.Minute, 6: 5 * time.Minute, 24: 5 * time.Minute, 72: 15 * time.Minute, 168: 30 * time.Minute,
}

// chart turns the minutes into at most a few hundred points per line.
func chart(samples []sample, app string, step time.Duration) *Metrics {
	type key struct{ name, of, unit string }
	type sum struct{ total, count, most float64 }
	lines := map[key]map[time.Time]*sum{}
	note := func(at time.Time, name, of, unit string, value float64) {
		k, bucket := key{name, of, unit}, at.Truncate(step)
		if lines[k] == nil {
			lines[k] = map[time.Time]*sum{}
		}
		if lines[k][bucket] == nil {
			lines[k][bucket] = &sum{}
		}
		s := lines[k][bucket]
		s.total, s.count, s.most = s.total+value, s.count+1, math.Max(s.most, value)
	}
	type traffic struct{ requests, errors float64 }
	seen := map[time.Time]*traffic{}
	for _, minute := range samples {
		note(minute.At, "cpu", "server", "percent", minute.Server.CPU)
		note(minute.At, "memory", "server", "percent", minute.Server.Memory)
		note(minute.At, "disk_used", "server", "percent", minute.Server.Disk)
		mine, ok := minute.Apps[app]
		if !ok {
			continue
		}
		for service, used := range mine.Services {
			note(minute.At, "cpu", service, "percent", used.CPU)
			note(minute.At, "memory", service, "percent", used.Memory)
			if used.Copies > 0 {
				note(minute.At, "copies", service, "count", float64(used.Copies))
			}
		}
		note(minute.At, "requests", "site", "per_minute", float64(mine.Requests))
		if mine.Requests > 0 {
			note(minute.At, "latency", "site", "milliseconds", mine.P95)
		}
		bucket := minute.At.Truncate(step)
		if seen[bucket] == nil {
			seen[bucket] = &traffic{}
		}
		seen[bucket].requests += float64(mine.Requests)
		seen[bucket].errors += float64(mine.Errors)
	}
	for bucket, t := range seen {
		if t.requests > 0 {
			note(bucket, "errors", "site", "percent", 100*t.errors/t.requests)
		}
	}
	found := &Metrics{StepS: int(step.Seconds()), Series: []Series{}}
	for k, buckets := range lines {
		line := Series{Name: k.name, Of: k.of, Unit: k.unit, Points: []Point{}}
		for at, s := range buckets {
			value := s.total / s.count
			if k.name == "latency" { // the worst minute, not an average of percentiles
				value = s.most
			}
			line.Points = append(line.Points, Point{At: at, Value: math.Round(value*100) / 100})
		}
		slices.SortFunc(line.Points, func(a, b Point) int { return a.At.Compare(b.At) })
		line.Points = line.Points[max(0, len(line.Points)-mostPoints):]
		found.Series = append(found.Series, line)
	}
	slices.SortFunc(found.Series, func(a, b Series) int {
		return cmp.Or(cmp.Compare(a.Of, b.Of), cmp.Compare(a.Name, b.Name))
	})
	return found
}

// visits counts what the proxy wrote about one application since the last look. The proxy writes
// the status and the duration of a request, and nothing about who sent it.
func visits(lines []byte) (requests, failed int, p95 float64) {
	var took []float64
	for _, line := range strings.Split(string(lines), "\n") {
		var visit struct {
			Status   int     `json:"status"`
			Duration float64 `json:"duration"`
		}
		if json.Unmarshal([]byte(line), &visit) != nil || visit.Status == 0 {
			continue
		}
		requests++
		if visit.Status >= 500 {
			failed++
		}
		took = append(took, visit.Duration*1000)
	}
	if len(took) > 0 {
		slices.Sort(took)
		p95 = math.Round(took[(len(took)*95-1)/100])
	}
	return requests, failed, p95
}

func percent(text string) float64 {
	value, _ := strconv.ParseFloat(strings.TrimSuffix(strings.TrimSpace(text), "%"), 64)
	return value
}
