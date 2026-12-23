package agent

import (
	"context"
	"encoding/base64"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"strings"
	"testing"
	"time"
)

// wire holds messages written by CloudPilot's own code (backend/tests/test_agent_wire.py).
type wire struct {
	ServerSeed       []byte            `json:"server_seed"`
	SealingSeed      []byte            `json:"sealing_seed"`
	CloudPilotKey    []byte            `json:"signed_by"`
	Secret           string            `json:"secret"`
	Order            string            `json:"order"`
	FollowedBy       Handover          `json:"followed_by"`
	Signatures       map[string]string `json:"order_signatures"`
	RequestSignature string            `json:"request_signature"`
}

func (w wire) order() Signed { return Signed{Body: w.Order, Signatures: w.Signatures} }

func examples(t *testing.T) (wire, *Identity) {
	t.Helper()
	var w wire
	if err := readJSON("testdata/wire.json", &w); err != nil {
		t.Fatal(err)
	}
	return w, &Identity{ServerID: "server-1", Key: w.ServerSeed, Sealing: w.SealingSeed, CloudPilot: w.CloudPilotKey}
}

func never(string) bool { return false }

func TestAnOrderFromCloudPilotIsUnderstood(t *testing.T) {
	w, id := examples(t)
	order, err := readOrder(id, w.order(), time.Unix(1767225600, 0), never)
	if err != nil {
		t.Fatal(err)
	}
	p := order.Plan
	if p.App != "cp-0b8f7f0e" || len(p.Services) != 3 || p.Database.Engine != "postgres" || p.Cache == nil {
		t.Fatalf("%+v", p)
	}
	secrets, err := id.openAll(p.Secrets, order.SealContext)
	if err != nil || secrets["API_KEY"] != w.Secret {
		t.Fatal(secrets, err)
	}
	if _, err := id.openAll(p.Secrets, "another-environment"); err == nil || !strings.Contains(err.Error(), "Enter it again") {
		t.Fatal(err)
	}
	for _, broken := range []string{"", "cps1.", "cps2.AAAA", "cps1.%%%", "cps1." + strings.Repeat("AAAA", 30)} {
		if _, err := id.open(broken, "x"); err == nil {
			t.Errorf("%q was opened", broken)
		}
	}
}

func TestOrdersThatAreRefused(t *testing.T) {
	w, id := examples(t)
	now := time.Unix(1767225600, 0)
	refuse := func(why string, id *Identity, sent Signed, at time.Time, done func(string) bool) {
		t.Helper()
		if _, err := readOrder(id, sent, at, done); err == nil || !strings.Contains(err.Error(), why) {
			t.Errorf("wanted %q, got %v", why, err)
		}
	}
	refuse("not signed", id, Signed{strings.Replace(w.Order, "DEPLOY", "DEPLAY", 1), w.Signatures}, now, never)
	for _, wrong := range []string{"AAAA", "%", "", w.FollowedBy.Signature} {
		refuse("not signed", id, Signed{w.Order, map[string]string{id.trusts(): wrong}}, now, never)
	}
	refuse("not signed", id, Signed{Body: w.Order}, now, never)
	other := *id
	other.ServerID = "server-2"
	refuse("another server", &other, w.order(), now, never)
	refuse("too old", id, w.order(), time.Unix(4102444801, 0), never)
	refuse("already", id, w.order(), now, func(string) bool { return true })

	c := newControl(t)
	mine := c.identity()
	for why, order := range map[string]string{
		"cannot be read":           `{`,
		"does not know the order":  `{"id":"1","server_id":"s","kind":"SHELL","expires_at":4102444800}`,
		"names no environment":     `{"id":"1","server_id":"s","kind":"DESTROY","app":"../etc","expires_at":4102444800}`,
		"not the one that was app": `{"id":"1","server_id":"s","kind":"DEPLOY","plan":"{}","plan_hash":"00","expires_at":4102444800}`,
	} {
		refuse(why, mine, c.signed(order), now, never)
	}
}

func TestTheKeyOfCloudPilotIsChangedOnlyByItself(t *testing.T) {
	w, id := examples(t)
	now := time.Unix(1767225600, 0)
	first := id.trusts()
	for _, next := range []Handover{
		{PublicKey: w.FollowedBy.PublicKey, Signature: w.Signatures[first]},
		{PublicKey: w.CloudPilotKey, Signature: w.FollowedBy.Signature},
		{},
	} {
		if err := id.follow(next); err == nil || id.trusts() != first {
			t.Errorf("followed %+v: %v", next, err)
		}
	}
	if err := id.follow(w.FollowedBy); err != nil || id.trusts() == first {
		t.Fatal(err)
	}
	// signed with both, so the order is as good as before; with the old key alone it is not
	if _, err := readOrder(id, w.order(), now, never); err != nil {
		t.Fatal(err)
	}
	old := map[string]string{first: w.Signatures[first], id.trusts(): w.Signatures[first]}
	if _, err := readOrder(id, Signed{w.Order, old}, now, never); err == nil {
		t.Fatal("the old key still counts")
	}
	c := newControl(t)
	mine := c.identity()
	if err := mine.follow(Handover{PublicKey: []byte("x"), Signature: c.sign(aboutHandover, encode([]byte("x")))}); err == nil {
		t.Fatal("followed something that is no key")
	}
}

func TestRequestsAreSignedAsCloudPilotExpects(t *testing.T) {
	w, id := examples(t)
	link := NewLink(id, "1")
	link.now = func() time.Time { return time.Unix(1767225600, 0) }
	req, err := link.request(context.Background(), http.MethodPost, "/agent/v1/work", map[string]string{"version": "1"})
	if err != nil {
		t.Fatal(err)
	}
	if got := req.Header.Get("X-CloudPilot-Signature"); got != w.RequestSignature {
		t.Fatalf("%s instead of %s", got, w.RequestSignature)
	}
}

// What the agent sends is kept in testdata/sent.json, which CloudPilot's tests read.
func TestWhatIsSent(t *testing.T) {
	sent := map[string]any{
		"facts": Facts{
			Hostname: "vps-1", OS: "ubuntu", OSVersion: "24.04", OSName: "Ubuntu 24.04 LTS", Arch: "amd64", CPUs: 2,
			MemoryMB: 3900, DiskTotalGB: 80.5, DiskFreeGB: 61.5, Docker: "29.1.0", Compose: "5.1.0",
			Can: []string{"fleet"}, Listeners: []Listener{{Port: 22, Process: "sshd"}, {Port: 5432, Process: "postgres"}},
		},
		"state":   summarize([]sample{busyMinute(0, 0), busyMinute(1, 1), busyMinute(2, 1)}),
		"report":  map[string]any{"steps": []StepReport{{Step: "BUILD", Status: "SUCCESS", Message: "Built 1 of 1 images", Log: []string{"#1 DONE"}}}},
		"outcome": Outcome{OK: true, Resources: []Thing{{Type: "container", Name: "web", ID: "c1"}}},
		"answers": []Answer{
			{Logs: &Logs{Lines: []LogLine{{At: aMinute(0), Service: "web", Copy: "0123abcd", Text: "listening"}}}},
			{Metrics: chart([]sample{{At: aMinute(0), Server: usage{CPU: 3, Memory: 40, Disk: 20}, Apps: map[string]appSample{
				"cp-0b8f7f0e": {Services: map[string]usage{"web": {CPU: 12.5, Memory: 30, Copies: 1}}, Requests: 200, Errors: 2, P95: 41},
			}}}, "cp-0b8f7f0e", time.Minute)},
			{Error: "this is not an application of CloudPilot"},
		},
	}
	fresh, err := json.MarshalIndent(sent, "", " ")
	if err != nil {
		t.Fatal(err)
	}
	const file = "testdata/sent.json"
	if os.Getenv("UPDATE_GOLDEN") != "" {
		if err := os.WriteFile(file, append(fresh, '\n'), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	kept, err := os.ReadFile(file)
	if err != nil || strings.TrimSpace(string(kept)) != string(fresh) {
		t.Fatalf("%s is old; run this with UPDATE_GOLDEN=1 (%v)", file, err)
	}
}

func TestAPlanCannotAskForMoreThanItMay(t *testing.T) {
	w, id := examples(t)
	order, err := readOrder(id, w.order(), time.Unix(1767225600, 0), never)
	if err != nil {
		t.Fatal(err)
	}
	for why, change := range map[string]func(*Plan){
		"too old":           func(p *Plan) { p.Version = 2 },
		"no valid name":     func(p *Plan) { p.App = "cp-../../etc" },
		"between 1 and":     func(p *Plan) { p.Services = nil },
		"proxy's image":     func(p *Plan) { p.ProxyImage = "caddy:latest" },
		"name of a service": func(p *Plan) { p.Services[0].Name = "a b" },
		"are called":        func(p *Plan) { p.Services[1].Name = p.Services[0].Name },
		"not of this env":   func(p *Plan) { p.Services[0].Image = "cloudpilot/cp-11111111/web:1" },
		"valid size":        func(p *Plan) { p.Services[0].MemoryMB = 0 },
		"valid port":        func(p *Plan) { p.Services[0].HealthPath = "health"; p.Services[0].Port = 80 },
		"not a domain":      func(p *Plan) { p.Site.Domain = "a.com {\n}" },
		"cannot be used":    func(p *Plan) { p.Site.Domain, p.Site.Port = "", 22 },
		"range of addr":     func(p *Plan) { p.Site.Allowed = []string{"everybody"} },
		"leads nowhere":     func(p *Plan) { p.Site.Routes[0].Path = "/a b" },
		"of a variable":     func(p *Plan) { p.Environment = map[string]string{"A=B": ""} },
		"does not exist":    func(p *Plan) { p.ReleaseCommands[0].Service = "nobody" },
		"a build makes":     func(p *Plan) { p.Builds[0].Image = "nginx:1" },
		"outside the rep":   func(p *Plan) { p.Builds[0].Context = "../.." },
		"build argument":    func(p *Plan) { p.Builds[0].Args = map[string]string{"--privileged": ""} },
		"the database \"":   func(p *Plan) { p.Database.Engine = "oracle" },
		"database's image":  func(p *Plan) { p.Database.Image = "postgres:17" },
		"cache's image":     func(p *Plan) { p.Cache.Image = "valkey:8" },
	} {
		var p Plan
		if err := json.Unmarshal([]byte(order.PlanText), &p); err != nil {
			t.Fatal(err)
		}
		change(&p)
		if err := p.Validate(); err == nil || !strings.Contains(err.Error(), why) {
			t.Errorf("wanted %q, got %v", why, err)
		}
	}
}

func TestAnIdentityIsPrivate(t *testing.T) {
	path := t.TempDir() + "/etc/agent.json"
	if _, err := LoadIdentity(path); err != ErrNotJoined {
		t.Fatal(err)
	}
	id, err := NewIdentity("https://api.example.com")
	if err != nil {
		t.Fatal(err)
	}
	if err := writeJSON(path, id); err != nil {
		t.Fatal(err)
	}
	if _, err := LoadIdentity(path); err == nil || !strings.Contains(err.Error(), "damaged") {
		t.Fatal("an identity without a place at CloudPilot:", err)
	}
	id.ServerID, id.CloudPilot = "s", newControl(t).public()
	if err := writeJSON(path, id); err != nil {
		t.Fatal(err)
	}
	info, _ := os.Stat(path)
	if again, err := LoadIdentity(path); err != nil || info.Mode().Perm() != 0o600 || string(again.Key) != string(id.Key) {
		t.Fatal(again, info.Mode(), err)
	}
	if err := os.WriteFile(path, []byte("{"), 0o600); err != nil {
		t.Fatal(err)
	}
	if _, err := LoadIdentity(path); err == nil {
		t.Fatal("half a file")
	}
}

func TestAnswersOfCloudPilot(t *testing.T) {
	status, answer := 503, "<html>"
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.WriteHeader(status)
		_, _ = io.WriteString(w, answer)
	}))
	defer server.Close()
	_, id := examples(t)
	id.API = server.URL
	link := NewLink(id, "1")
	if _, err := link.work(context.Background(), nil, nil); err == nil || err.Error() != "CloudPilot answered with HTTP 503" {
		t.Fatal(err)
	}
	status, answer = 409, `{"error":{"message":"CloudPilot no longer waits for this work."}}`
	if err := link.finish(context.Background(), "1", Outcome{}); err == nil || !strings.Contains(err.Error(), "no longer waits") {
		t.Fatal(err)
	}
	if _, err := link.source(context.Background(), "1"); err == nil || !strings.Contains(err.Error(), "no longer waits") {
		t.Fatal(err)
	}
	server.Close()
	if _, err := link.source(context.Background(), "1"); err == nil {
		t.Fatal("nobody is there")
	}
}

func encode(raw []byte) string { return base64.StdEncoding.EncodeToString(raw) }
