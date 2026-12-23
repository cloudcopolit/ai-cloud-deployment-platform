package agent

import (
	"context"
	"io"
	"os"
	"strings"
	"testing"
	"time"
)

func aMinute(n int) time.Time { return time.Date(2026, 1, 1, 0, n, 0, 0, time.UTC) }

func TestTheNewestMatchingLinesAreKept(t *testing.T) {
	k := &keeper{service: "web", copy: "0123abcd", search: "error", limit: 2}
	text := "2026-01-01T00:00:01.5Z Error: one\n" +
		"2026-01-01T00:00:02Z fine\n" +
		"2026-01-01T00:00:03Z \x1b[31mERROR\x1b[0m two \xff\n" +
		"no time error\n" +
		"2026-01-01T00:00:04Z error three\r\n" +
		"2026-01-01T00:00:05Z error four\n" +
		"2026-01-01T00:00:06Z error without an end"
	for i := 0; i < len(text); i += 7 { // it arrives in pieces
		if _, err := k.Write([]byte(text[i:min(i+7, len(text))])); err != nil {
			t.Fatal(err)
		}
	}
	other := &keeper{lines: []LogLine{{At: aMinute(0), Service: "api", Text: "earlier"}}}
	found := newest([]*keeper{k, other}, 2)
	var said []string
	for _, line := range found.Lines {
		said = append(said, line.Text)
	}
	if strings.Join(said, "|") != "error three|error four" || !found.More {
		t.Fatalf("%q, more: %v", said, found.More)
	}
	if got := clean("\x1b[1;31mERROR\x1b[0m two \xff\x00\tend"); got != "ERROR two ?\tend" {
		t.Errorf("%q", got)
	}
	if got := clean(strings.Repeat("ä", 3*longestLine)); len([]rune(got)) != longestLine {
		t.Errorf("a line of %d", len([]rune(got)))
	}
}

func TestVisitsAreCounted(t *testing.T) {
	lines := `{"level":"info","status":200,"duration":0.010}
{"level":"info","status":404,"duration":0.020}
{"level":"error","status":502,"duration":0.500}
not a line
{"level":"info","msg":"something else"}
`
	if requests, failed, p95 := visits([]byte(lines)); requests != 3 || failed != 1 || p95 != 500 {
		t.Fatal(requests, failed, p95)
	}
	if requests, _, p95 := visits(nil); requests != 0 || p95 != 0 {
		t.Fatal(requests, p95)
	}
}

func TestAChart(t *testing.T) {
	var samples []sample
	for minute := range 10 {
		s := sample{At: aMinute(minute), Server: usage{CPU: 10}, Apps: map[string]appSample{
			"cp-11111111": {Services: map[string]usage{"web": {CPU: 99}}, Requests: 1000},
		}}
		if minute != 7 { // it was not there for a minute
			s.Apps[testName] = appSample{Services: map[string]usage{"web": {CPU: float64(minute)}}, Requests: 10 * minute, Errors: minute, P95: float64(minute)}
		}
		samples = append(samples, s)
	}
	found := chart(samples, testName, 5*time.Minute)
	values := map[string][]float64{}
	for _, series := range found.Series {
		for _, point := range series.Points {
			values[series.Of+" "+series.Name] = append(values[series.Of+" "+series.Name], point.Value)
		}
	}
	for name, want := range map[string][]float64{
		"web cpu":       {2, 7}, // averages; the missing minute does not count
		"site requests": {20, 70},
		"site errors":   {10, 10},
		"site latency":  {4, 9}, // the worst minute
		"server cpu":    {10, 10},
	} {
		if got := values[name]; len(got) != 2 || got[0] != want[0] || got[1] != want[1] {
			t.Errorf("%s: %v instead of %v", name, got, want)
		}
	}
	if found.StepS != 300 {
		t.Error(found.StepS)
	}
}

const testName = "cp-0b8f7f0e"

func TestAWeekIsRemembered(t *testing.T) {
	m := newMachine(t)
	now := aMinute(0)
	m.now = func() time.Time { return now }
	for day := range 12 {
		now = aMinute(0).Add(time.Duration(day) * 24 * time.Hour)
		if err := m.remember(sample{At: now, Apps: map[string]appSample{testName: {Requests: day}}}); err != nil {
			t.Fatal(err)
		}
	}
	files, err := os.ReadDir(m.path("history"))
	if err != nil || len(files) != historyDays+1 {
		t.Fatal(len(files), err)
	}
	var q Question
	q.Kind, q.Ask.App, q.Ask.Hours = "METRICS", testName, 72
	answer := m.answer(context.Background(), q)
	if answer.Error != "" || answer.Metrics.StepS != 900 {
		t.Fatalf("%+v", answer)
	}
	for _, series := range answer.Metrics.Series {
		if series.Name == "requests" && len(series.Points) != 3 {
			t.Errorf("%+v", series.Points)
		}
	}
}

func TestOnlyApplicationsOfCloudPilotAreRead(t *testing.T) {
	m := newMachine(t)
	m.run = func(context.Context, io.Reader, io.Writer, string, ...string) error {
		t.Error("it started a program")
		return nil
	}
	for _, app := range []string{"", "nginx", "cp-0b8f7f0e --privileged", "../etc"} {
		var q Question
		q.Kind, q.Ask.App = "LOGS", app
		if answer := m.answer(context.Background(), q); !strings.Contains(answer.Error, "not an application") {
			t.Errorf("%q: %+v", app, answer)
		}
	}
	var q Question
	q.Kind, q.Ask.App = "FILES", testName
	if answer := m.answer(context.Background(), q); !strings.Contains(answer.Error, "too old") {
		t.Errorf("%+v", answer)
	}
}

func TestTheAccessLogIsReadFromWhereItWasLeft(t *testing.T) {
	m := newMachine(t)
	w := &watcher{host: m.Host}
	file := m.accessLog(testName)
	if err := os.MkdirAll(m.path("proxy", "access"), 0o700); err != nil {
		t.Fatal(err)
	}
	write := func(text string) {
		f, err := os.OpenFile(file, os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0o600)
		if err != nil {
			t.Fatal(err)
		}
		defer f.Close()
		if _, err := f.WriteString(text); err != nil {
			t.Fatal(err)
		}
	}
	read := func(want string) {
		t.Helper()
		if got := string(w.newVisits(testName)); got != want {
			t.Errorf("%q instead of %q", got, want)
		}
	}
	write("before\n")
	read("") // the agent just started: those were counted, or are gone
	write("one\ntw")
	read("one\n")
	write("o\n")
	read("two\n")
	read("")
	if err := os.Rename(file, file+".old"); err != nil {
		t.Fatal(err)
	}
	write("three\n")
	read("three\n")
}

func busyMinute(at, copies int) sample {
	return sample{At: aMinute(at), Server: usage{CPU: 50, Memory: 60, Disk: float64(70 + at)}, Apps: map[string]appSample{
		"cp-0b8f7f0e": {Services: map[string]usage{"web": {CPU: float64(10 * at), Memory: 30, Copies: copies, Wanted: 1}}, Requests: 100, Errors: at},
	}}
}

func TestTheStateIsAboutTheLastMinutes(t *testing.T) {
	if summarize([]sample{busyMinute(0, 1), busyMinute(1, 1)}) != nil {
		t.Error("two minutes say nothing yet")
	}
	// the first minute knows nothing of a service that came later
	first := busyMinute(0, 1)
	first.Apps = nil
	got := summarize([]sample{first, busyMinute(1, 0), busyMinute(2, 1)})
	if got.Server != (Doing{CPU: 50, Memory: 60, Disk: 72}) {
		t.Errorf("%+v", got.Server)
	}
	app := got.Apps["cp-0b8f7f0e"]
	if app.Requests != 200 || app.Errors != 3 || app.Services["web"] != (Doing{CPU: 15, Memory: 30, Down: 1}) {
		t.Errorf("%+v", app)
	}
}
