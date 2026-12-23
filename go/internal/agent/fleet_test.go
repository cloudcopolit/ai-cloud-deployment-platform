package agent

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
	"time"

	"github.com/cloudcopolit/ai-cloud-deployment-platform/go/internal/bridge"
)

func key(of byte) []byte { return bytes.Repeat([]byte{of}, 32) }

func fleetPlan(t *testing.T) *Plan {
	p := examplePlan(t)
	p.Version = 2
	p.Fleet = &Fleet{
		Port:   7443,
		Main:   FleetServer{ID: "server-1", Name: "web-1", Key: key(1), Address: "203.0.113.9"},
		Others: []FleetServer{{ID: "server-2", Name: "web-2", Key: key(2)}},
	}
	return p
}

func TestAPlanForSeveralServersIsLookedAtClosely(t *testing.T) {
	p := fleetPlan(t)
	if err := p.Validate(); err != nil {
		t.Fatal(err)
	}
	if !p.isMain("server-1") || p.isMain("server-2") || !p.has("server-2") || p.has("server-3") || len(p.fronts()) != 2 {
		t.Error("the parts of the servers are mixed up")
	}
	for why, change := range map[string]func(*Plan){
		"too old":           func(p *Plan) { p.Version = 3 },
		"port 80":           func(p *Plan) { p.Fleet.Port = 80 },
		"port 9000":         func(p *Plan) { p.Site.Domain, p.Site.Port, p.Fleet.Port = "", 9000, 9000 },
		"no address":        func(p *Plan) { p.Fleet.Main.Address = "web-1.example.com; rm" },
		"between 1 and 4":   func(p *Plan) { p.Fleet.Others = nil },
		"told apart":        func(p *Plan) { p.Fleet.Others[0].ID = "server-1" },
		"be told apart":     func(p *Plan) { p.Fleet.Others[0].Key = key(2)[:31] },
		"cannot be told":    func(p *Plan) { p.Fleet.Others[0].ID = "../x" },
		"has no valid size": func(p *Plan) { p.Services[0].Copies, p.Services[0].Most = 2, 1 },
	} {
		p := fleetPlan(t)
		change(p)
		if err := p.Validate(); err == nil || !strings.Contains(err.Error(), why) {
			t.Errorf("wanted %q, got %v", why, err)
		}
	}
	p = fleetPlan(t)
	p.Fleet = nil
	if err := p.Validate(); err == nil {
		t.Error("a second version without servers is nothing this agent knows")
	}
}

func TestAnOrderIsForAServerOfItsPlan(t *testing.T) {
	c := newControl(t)
	id := c.identity()
	c.deploy(fleetPlan(t)) // this server is "s", and not in it
	if _, err := readOrder(id, c.signed(c.queue[0]), time.Now(), never); err == nil || err.Error() != "the plan does not name this server" {
		t.Fatal(err)
	}
}

func TestTheProxyAsksHowTheOthersAre(t *testing.T) {
	p := fleetPlan(t)
	entry := entryOf(p)
	entry.Others = map[string][]string{"web": {"cp-0b8f7f0e-bridge:10001"}}
	entry.Health = map[string]question{"web": {"/health", "3xx"}}
	got := (&sites{Apps: map[string]siteEntry{p.App: entry}}).caddyfile()
	want := `			reverse_proxy cp-0b8f7f0e-9f86d081-web:8080 cp-0b8f7f0e-bridge:10001 {
				lb_policy least_conn
				lb_try_duration 10s
				fail_duration 10s
				health_uri /health
				health_status 3xx
				health_interval 5s
				health_timeout 4s
				health_headers {
					Host shop.example.com
				}
			}
		}
`
	if !strings.Contains(got, want) || !strings.Contains(got, "reverse_proxy cp-0b8f7f0e-9f86d081-api:8080\n") {
		t.Errorf("%s", got)
	}
}

func TestPortsOfTheBridgeStayWhileVisitorsUseThem(t *testing.T) {
	p := fleetPlan(t)
	first := entrancesFor(p, nil)
	want := []bridge.Entrance{{Port: 10000, Peer: "server-2", Service: "api"}, {Port: 10001, Peer: "server-2", Service: "web"}}
	if !reflect.DeepEqual(first, want) {
		t.Fatalf("%+v", first)
	}
	// a server goes, another one comes, and a service is new
	p.Fleet.Others = []FleetServer{{ID: "server-3", Key: key(3)}, {ID: "server-2", Key: key(2)}}
	p.Services = append(p.Services, Service{Name: "docs", Port: 80})
	second := entrancesFor(p, append(first, bridge.Entrance{Port: 10002, Peer: "server-9", Service: "web"}))
	seen := map[int]bool{}
	for _, e := range second {
		if seen[e.Port] || e.Peer == "server-9" {
			t.Errorf("%+v", second)
		}
		seen[e.Port] = true
	}
	if len(second) != 6 || !reflect.DeepEqual(second[:2], first) {
		t.Errorf("%+v", second)
	}
}

func TestTheBridgeSeesOneFolderAndOpensOnePort(t *testing.T) {
	p := fleetPlan(t)
	type file struct {
		Services map[string]map[string]any
	}
	read := func(c bridge.Config) map[string]any {
		t.Helper()
		raw, err := bridgeFile(p, program{"/usr/local/bin/cloudpilot-agent", "abc"}, "/opt/cloudpilot/apps/x/bridge", c)
		if err != nil {
			t.Fatal(err)
		}
		var f file
		if err := json.Unmarshal(raw, &f); err != nil || len(f.Services) != 1 {
			t.Fatal(err, string(raw))
		}
		return f.Services["bridge"]
	}
	main := read(bridge.Config{})
	if !reflect.DeepEqual(main["ports"], []any{"7443:7443"}) || main["read_only"] != true || len(main["volumes"].([]any)) != 2 {
		t.Errorf("%v", main)
	}
	other := read(bridge.Config{Main: &bridge.Peer{}, Listen: map[string]string{"database": ":5432", "cache": ":6379"}})
	aliases := other["networks"].(map[string]any)["app"].(map[string]any)["aliases"]
	if _, open := other["ports"]; open || !reflect.DeepEqual(aliases, []any{"cache", "database"}) {
		t.Errorf("%v", other)
	}
}

// ───────────────────────── more copies ─────────────────────────

func TestCopiesFollowTheLoadSlowly(t *testing.T) {
	may := Scale{Least: 2, Most: 6}
	minutes := func(n int, cpu float64, copies int) []usage {
		all := make([]usage, n)
		for i := range all {
			all[i] = usage{CPU: cpu, Copies: copies, Wanted: copies}
		}
		return all
	}
	for _, c := range []struct {
		why     string
		minutes []usage
		since   time.Duration
		want    int
	}{
		{"nothing is known yet", nil, time.Hour, 2},
		{"one busy minute is no reason", minutes(1, 99, 2), time.Hour, 2},
		{"two are", minutes(2, 80, 2), time.Hour, 3},
		{"half as many more when there are many", minutes(2, 80, 4), time.Hour, 6},
		{"but not right after the last time", minutes(2, 80, 3), time.Minute, 3},
		{"never above what was approved", minutes(2, 99, 6), time.Hour, 6},
		{"less than before is still busy enough", minutes(10, 45, 4), time.Hour, 4},
		{"quiet for ten minutes", minutes(10, 20, 4), time.Hour, 3},
		{"not yet ten", minutes(9, 1, 4), time.Hour, 4},
		{"never below what was approved", minutes(10, 0, 2), time.Hour, 2},
		{"copies are missing: that is no load", minutes(10, 0, 1), time.Hour, 2},
		{"a smaller limit counts at once", minutes(3, 60, 8), time.Hour, 6},
	} {
		if got := may.wanted(c.minutes, c.since); got != c.want {
			t.Errorf("%s: %d instead of %d", c.why, got, c.want)
		}
	}
	p := fleetPlan(t)
	for i := range p.Services {
		p.Services[i].Most = 5
	}
	if len(scaleOf(p, "server-1")) != 3 || len(scaleOf(p, "server-2")) != 2 {
		t.Error("a worker grows on the main server only")
	}
}

func TestGrowingLeavesTheServerItsMemory(t *testing.T) {
	m := newMachine(t)
	busy := sample{Apps: map[string]appSample{"cp-0b8f7f0e": {Services: map[string]usage{"web": {CPU: 90, Copies: 4}}}}}
	if err := m.saveApp("cp-0b8f7f0e", AppState{Release: "9f86d081", Scale: map[string]Scale{"web": {Least: 1, Most: 9, MemoryMB: 512}}}); err != nil {
		t.Fatal(err)
	}
	look := func(available string) string {
		m.ran = nil
		m.write("proc/meminfo", "MemAvailable: "+available+" kB\n")
		w := &watcher{host: m.Host, recent: []sample{busy, busy}, tell: func(string, ...any) {}}
		w.scale(context.Background())
		return strings.Join(m.ran, "\n")
	}
	if ran := look("8000000"); !strings.HasSuffix(ran, "--no-recreate --scale web=6 web") {
		t.Error(ran)
	}
	if ran := look("900000"); !strings.HasSuffix(ran, "web=5 web") { // room for one
		t.Error(ran)
	}
	if ran := look("700000"); ran != "" {
		t.Error(ran)
	}
	m.busy.Lock() // a deployment is on its way
	if ran := look("8000000"); ran != "" {
		t.Error(ran)
	}
	m.busy.Unlock()
	m.fail["docker compose"] = true
	look("8000000") // it is said, and nothing else happens
}

// ───────────────────────── images ─────────────────────────

func TestAnImageHasTwoPlaces(t *testing.T) {
	const digest = "@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0"
	const here, there = "public.ecr.aws/docker/library/caddy:2-alpine" + digest, "docker.io/library/caddy:2-alpine" + digest
	if mirrorOf(here) != there || mirrorOf("public.ecr.aws/docker/library/caddy:2-alpine") != "" || mirrorOf("ghcr.io/x/y"+digest) != "" {
		t.Error(mirrorOf(here))
	}
	m, ctx := newMachine(t), context.Background()
	m.fail["docker image inspect"] = true
	if name, err := m.ensureImage(ctx, here); err != nil || name != here || !m.did("docker pull --quiet public.ecr.aws") {
		t.Fatal(name, err)
	}
	m.fail["docker pull --quiet public.ecr.aws"] = true
	if name, err := m.ensureImage(ctx, here); err != nil || name != there {
		t.Fatal(name, err)
	}
	m.fail["docker pull"] = true
	if _, err := m.ensureImage(ctx, here); err == nil || !strings.Contains(err.Error(), "could not be fetched") {
		t.Fatal(err)
	}
	// once it is here nobody is asked again, whatever its name is
	m.fail = map[string]bool{"docker image inspect --format {{.Id}} public.ecr.aws": true, "docker pull": true}
	if name, err := m.ensureImage(ctx, here); err != nil || name != there {
		t.Fatal(name, err)
	}
}

func TestABuildTakesItsBaseFromTheOtherPlace(t *testing.T) {
	const digest = "@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0"
	m := newMachine(t)
	m.write("src/Dockerfile", "FROM --platform=$BUILDPLATFORM public.ecr.aws/docker/library/node:24"+digest+" AS build\nRUN x\nfrom build\nFROM public.ecr.aws/docker/library/node:24"+digest+"\n")
	plain, tries := m.run, []string{}
	said := "failed to resolve source metadata for public.ecr.aws/docker/library/node:24"
	m.run = func(ctx context.Context, in io.Reader, out io.Writer, name string, args ...string) error {
		if tries = append(tries, strings.Join(args, " ")); len(tries) == 1 {
			return &Failure{Program: "docker", Log: []string{said}, Err: errors.New("exit status 1")}
		}
		return plain(ctx, in, out, name, args...)
	}
	d := &deployment{Host: m.Host, plan: examplePlan(t)}
	b := Build{Image: "cloudpilot/cp-0b8f7f0e/web:1", Context: ".", Dockerfile: "Dockerfile"}
	folder := filepath.Join(m.root, "src")
	if err := d.buildOne(context.Background(), folder, b, &transcript{}); err != nil || len(tries) != 2 {
		t.Fatal(err, tries)
	}
	if want := "--build-context public.ecr.aws/docker/library/node:24" + digest + "=docker-image://docker.io/library/node:24" + digest; strings.Count(tries[1], "--build-context") != 1 || !strings.Contains(tries[1], want) {
		t.Error(tries[1])
	}
	// broken code is not built twice
	tries, said = nil, "RUN npm ci did not complete successfully: exit code 1"
	if err := d.buildOne(context.Background(), folder, b, &transcript{}); err == nil || len(tries) != 1 {
		t.Error(err, tries)
	}
}

// ───────────────────────── another server gives up ─────────────────────────

func TestAnotherServerDoesNotWaitForever(t *testing.T) {
	m, c := newMachine(t), newControl(t)
	c.id = "server-2"
	id := c.identity()
	m.answers["docker version"], m.answers["docker compose version"] = "29", "5"
	p := fleetPlan(t)
	p.Fleet.Main.Address, p.Fleet.Port = "127.0.0.1", 1025 // nobody is there
	var steps []StepReport
	d := &deployment{Host: m.Host, id: id, plan: p, tell: func(s StepReport) { steps = append(steps, s) }}
	_, err := d.deploy(context.Background())
	var known *problem
	if !errors.As(err, &known) || known.code != "OTHER_SERVER_FAILED" || !strings.Contains(err.Error(), "web-1 does not answer at 127.0.0.1:1025") {
		t.Fatal(err)
	}
	if waited := m.clock.Sub(newMachine(t).clock); waited < noContactFor || waited > 2*noContactFor {
		t.Error("it waited", waited)
	}
	if last := steps[len(steps)-1]; last.Step != "SERVERS" || last.Status != "FAILED" || m.did("docker build") {
		t.Errorf("%+v", steps)
	}
	if info, err := os.Stat(filepath.Join(string(m.bridge(p.App)), "keys.json")); err != nil || info.Mode().Perm() != 0o600 {
		t.Error("the key of the bridge can be read by others", err)
	}
}
