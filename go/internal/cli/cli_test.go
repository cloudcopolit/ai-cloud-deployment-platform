package cli

import (
	"bytes"
	"context"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"strings"
	"sync"
	"testing"
	"time"
)

const (
	shop       = "11111111-1111-4111-8111-111111111111"
	staging    = "22222222-2222-4222-8222-222222222222"
	production = "33333333-3333-4333-8333-333333333333"
	deployment = "44444444-4444-4444-8444-444444444444"
	delivery   = "55555555-5555-4555-8555-555555555555"
	sha        = "abcdef0123456789abcdef0123456789abcdef01"
	planHash   = "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08"
)

type call struct{ Route, Path, Body string }

// world is a CloudPilot that answers from a script. An address with several answers gives them
// one after another and stays with the last.
type world struct {
	busy    sync.Mutex
	t       *testing.T
	answers map[string][]any
	calls   []call
	env     map[string]string
	file    string
	in      string
	typed   bool // a person sits in front of the terminal
	out     bytes.Buffer
	err     bytes.Buffer
	url     string
	pauses  int
}

type refusal struct {
	status  int
	message string
}

func newWorld(t *testing.T) *world {
	w := &world{t: t, env: map[string]string{}, file: filepath.Join(t.TempDir(), "account.json"), answers: map[string][]any{
		"GET /auth/me":  {m{"id": "u1", "name": "Mona"}},
		"GET /meta":     {m{"app_url": "https://app.example.com"}},
		"GET /projects": {[]any{m{"id": shop, "name": "Demo Shop"}}},
		"GET /projects/" + shop + "/environments": {[]any{
			m{"id": staging, "project_id": shop, "name": "staging", "size": "staging", "live_deployment_id": deployment,
				"latest_deployment_status": "SUCCESS", "url": "https://staging.example.com"},
			m{"id": production, "project_id": shop, "name": "production", "size": "production"},
		}},
	}}
	server := httptest.NewServer(w)
	t.Cleanup(server.Close)
	w.url = server.URL
	w.env["CLOUDPILOT_API_URL"], w.env["CLOUDPILOT_TOKEN"] = w.url, "cpt_test"
	return w
}

type m = map[string]any

func (w *world) ServeHTTP(res http.ResponseWriter, req *http.Request) {
	// a command that ran out of time leaves a request behind, and the next one comes meanwhile
	w.busy.Lock()
	defer w.busy.Unlock()
	body, _ := io.ReadAll(req.Body)
	route := req.Method + " " + req.URL.Path
	w.calls = append(w.calls, call{route, req.URL.Path, string(body)})
	left, known := w.answers[route]
	if !known || !inTheAPI(w.t, route) {
		w.t.Errorf("unexpected: %s %s", route, body)
		res.WriteHeader(http.StatusNotFound)
		return
	}
	answer := left[0]
	if len(left) > 1 {
		w.answers[route] = left[1:]
	}
	if no, is := answer.(refusal); is {
		res.WriteHeader(no.status)
		answer = m{"error": m{"code": "X", "message": no.message}}
	}
	_ = json.NewEncoder(res).Encode(answer)
}

var (
	anID      = regexp.MustCompile(`[0-9a-f]{8}-[0-9a-f-]{27}`)
	parameter = regexp.MustCompile(`\{[a-z_]+\}`)
)

// inTheAPI keeps this fake honest: it answers only what the real one knows.
func inTheAPI(t *testing.T, route string) bool {
	raw, err := os.ReadFile("../api/testdata/outline.json")
	if err != nil {
		t.Error(err)
		return false
	}
	var outline struct{ Routes []string }
	if err := json.Unmarshal(raw, &outline); err != nil {
		t.Error(err)
	}
	return slices.ContainsFunc(outline.Routes, func(known string) bool {
		return parameter.ReplaceAllString(known, "*") == anID.ReplaceAllString(route, "*")
	})
}

func (w *world) run(args ...string) int {
	w.t.Helper()
	w.out.Reset()
	w.err.Reset()
	app := New("test", "")
	app.In, app.Out, app.Err, app.Terminal = strings.NewReader(w.in), &w.out, &w.err, w.typed
	app.Env = func(name string) string { return w.env[name] }
	app.File = func() (string, error) { return w.file, nil }
	app.Pause = func(ctx context.Context, _ time.Duration) error {
		w.pauses++
		return ctx.Err()
	}
	return app.Run(context.Background(), args)
}

func (w *world) expect(code int, out, err string, args ...string) {
	w.t.Helper()
	if got := w.run(args...); got != code {
		w.t.Fatalf("%v: exit code %d instead of %d\n%s%s", args, got, code, &w.out, &w.err)
	}
	if !strings.Contains(w.out.String(), out) || !strings.Contains(w.err.String(), err) {
		w.t.Fatalf("%v printed\n%s\nand said\n%s\ninstead of %q and %q", args, &w.out, &w.err, out, err)
	}
}

func (w *world) sent(route string) []string {
	w.busy.Lock()
	defer w.busy.Unlock()
	var bodies []string
	for _, c := range w.calls {
		if c.Route == route {
			bodies = append(bodies, c.Body)
		}
	}
	return bodies
}

func deployed(status string, more m) m {
	d := m{
		"id": deployment, "project_id": shop, "environment": m{"id": production, "name": "production"},
		"status": status, "terminal": slices.Contains([]string{"SUCCESS", "FAILED", "CANCELLED"}, status),
		"kind": "release", "commit_sha": sha, "created_at": "2026-12-23T10:00:00Z", "plan_hash": planHash,
	}
	for name, value := range more {
		d[name] = value
	}
	return d
}

func delivered(status string, more m) m {
	d := m{
		"id": delivery, "status": status, "terminal": slices.Contains([]string{"SUCCESS", "FAILED", "BLOCKED"}, status),
		"branch": "main", "commit_sha": sha, "commit_message": "Faster \x1b[31mcheckout",
	}
	for name, value := range more {
		d[name] = value
	}
	return d
}

var plan = m{
	"plan_summary": m{"add": 1, "change": 2, "replace": 0, "destroy": 1, "resources": []any{
		m{"address": "aws_ecs_service.api", "action": "update"}, m{"address": "aws_sqs_queue.old", "action": "delete"},
	}},
	"cost_estimate": m{"monthly_total": 41.5, "monthly_change": -3},
}

func step(kind, status string) m {
	return m{"step_type": kind, "status": status, "started_at": "2026-12-23T10:00:00Z", "completed_at": "2026-12-23T10:01:20Z"}
}

func with(a m, b m) m {
	both := m{}
	for _, part := range []m{a, b} {
		for name, value := range part {
			both[name] = value
		}
	}
	return both
}

// ───────────────────────── signing in ─────────────────────────

func TestSigningInKeepsTheTokenForItsOwnAddress(t *testing.T) {
	w := newWorld(t)
	w.env = map[string]string{}
	w.expect(1, "", "where is CloudPilot?", "whoami")
	w.expect(2, "", "--api", "login")
	w.in = "ghp_somethingelse\n"
	w.expect(1, "", "not a CloudPilot token", "login", "--api", w.url)
	w.in, w.typed = "cpt_secret\n", true
	w.expect(0, "", "Signed in as Mona", "login", "--api", w.url+"/")
	if strings.Contains(w.out.String()+w.err.String(), "cpt_secret") {
		t.Fatal("the token is on the screen")
	}
	w.expect(0, "Mona\n", "", "whoami")
	w.expect(0, `"name": "Mona"`, "", "whoami", "--json")
	w.env["CLOUDPILOT_API_URL"] = "https://elsewhere.example.com"
	w.expect(1, "", "not signed in", "whoami")
	delete(w.env, "CLOUDPILOT_API_URL")
	w.expect(0, "", "until you revoke it", "logout")
	w.expect(1, "", "where is CloudPilot?", "whoami")
	w.in = ""
	w.expect(1, "", "nothing came in", "login", "--api", w.url)
	w.in = "cpt_x"
	w.expect(1, "", "https://", "login", "--api", "http://api.example.com")
	if err := os.WriteFile(w.file, []byte("{"), 0o600); err != nil {
		t.Fatal(err)
	}
	w.expect(1, "", "cannot read", "whoami")
}

func TestARefusedTokenIsNotKept(t *testing.T) {
	w := newWorld(t)
	w.answers["GET /auth/me"] = []any{refusal{401, "Not authenticated."}}
	w.in = "cpt_old"
	w.expect(1, "", "Not authenticated.", "login")
	if _, err := os.Stat(w.file); err == nil {
		t.Fatal("kept")
	}
}

// ───────────────────────── finding things ─────────────────────────

func TestWrongCommands(t *testing.T) {
	w := newWorld(t)
	w.expect(2, "", "Commands:")
	w.expect(0, "Commands:", "", "help")
	w.expect(0, "test", "", "version")
	w.expect(2, "", "no command", "destroy-everything")
	w.expect(2, "", "Usage: cloudpilot deploy ENVIRONMENT", "deploy")
	w.expect(2, "", "one word too many", "deploy", "a", "b")
	w.expect(2, "", "not defined", "deploy", "a", "--force")
	w.expect(0, "", "how long to follow it", "deploy", "--help")
	w.expect(2, "", "named by its id", "status", "latest")
	if len(w.calls) != 0 {
		t.Fatalf("CloudPilot was called: %v", w.calls)
	}
}

func TestProjectsAndEnvironments(t *testing.T) {
	w := newWorld(t)
	w.expect(0, "demo-shop  Demo Shop", "", "projects")
	w.expect(0, "demo-shop/staging     staging     success            https://staging.example.com", "", "environments")
	w.expect(0, "demo-shop/production  production  none               -", "", "environments", "Demo Shop")
	w.expect(1, "", `no project "other". There is: demo-shop`, "environments", "other")
	w.expect(1, "", `no environment "qa". There is: staging, production`, "deployments", "demo-shop/qa")
	w.answers["GET /projects/"+shop+"/deployments"] = []any{[]any{
		deployed("SUCCESS", nil), deployed("SUCCESS", m{"environment": m{"id": staging, "name": "staging"}, "commit_sha": "1234567"}),
	}}
	w.expect(0, "release  abcdef0  success", "", "deployments", "production") // the only project
	if strings.Contains(w.out.String(), "1234567") {
		t.Fatal("staging is another environment")
	}
	w.answers["GET /projects"] = []any{[]any{m{"id": shop, "name": "a"}, m{"id": "x", "name": "A"}}}
	w.expect(1, "", "write the project too", "deployments", "production")
	w.expect(1, "", "2 things are called", "deployments", "a/production")
	w.answers["GET /projects"] = []any{[]any{}}
	w.expect(0, "", "Nothing here yet", "projects")
	w.expect(0, "[]", "", "projects", "--json")
}

// ───────────────────────── deploying ─────────────────────────

func TestACommitGoesLiveAfterSomebodyApproves(t *testing.T) {
	w := newWorld(t)
	w.answers["POST /environments/"+production+"/deliveries"] = []any{delivered("CHECKING", nil)}
	w.answers["GET /deliveries/"+delivery] = []any{
		delivered("CHECKING", m{"checks": []any{m{"name": "test", "state": "pending"}, m{"name": "lint", "state": "passed"}}}),
		delivered("ANALYZING", nil), delivered("DEPLOYING", m{"deployment_id": deployment}), delivered("SUCCESS", m{"deployment_id": deployment}),
	}
	waits := with(plan, m{"steps": []any{step("BUILD", "SUCCESS"), step("PLAN", "SUCCESS")}})
	w.answers["GET /deployments/"+deployment] = []any{
		deployed("BUILDING", nil), deployed("BUILDING", m{"steps": []any{m{"step_type": "BUILD", "status": "RUNNING"}}}),
		deployed("AWAITING_APPROVAL", waits), deployed("AWAITING_APPROVAL", waits),
		deployed("AWAITING_APPROVAL", with(waits, m{"approval": m{"status": "APPROVED"}})),
		deployed("SUCCESS", m{"url": "https://shop.example.com"}),
	}
	w.answers["POST /deployments/"+deployment+"/apply"] = []any{m{}}
	w.expect(0, "https://shop.example.com\n", "", "deploy", "demo-shop/production", "--commit", strings.ToUpper(sha))
	if w.out.String() != "https://shop.example.com\n" {
		t.Fatalf("a script reads more than the address: %q", &w.out)
	}
	said := w.err.String()
	for _, wanted := range []string{
		"Commit abcdef0 of main goes to production: Faster [31mcheckout\n", // no escape sequence
		"Waiting for the checks of this commit: test\n", "Reading the code\n",
		"See https://app.example.com/projects/" + shop + "/deployments/" + deployment,
		"  running  Build the application\n", "  done     Build the application (1m20s)\n",
		"The plan: 1 to delete, 0 to replace, 2 to change, 1 to add.\n  delete aws_sqs_queue.old\n  About $41.50 a month (-3.00).\n",
		"It waits for somebody to approve this plan.\n  cloudpilot approve " + deployment, "Done.",
	} {
		if strings.Count(said, wanted) != 1 {
			t.Errorf("%q is not there once:\n%s", wanted, said)
		}
	}
	if got := w.sent("POST /environments/" + production + "/deliveries"); got[0] != `{"commit_sha":"`+sha+`"}` {
		t.Error(got)
	}
	if len(w.sent("POST /deployments/"+deployment+"/approve")) != 0 || len(w.sent("POST /deployments/"+deployment+"/apply")) != 1 {
		t.Error("only a person approves; the program starts what is approved")
	}
}

func TestAPipelineMayApproveWhenItIsToldTo(t *testing.T) {
	w := newWorld(t)
	w.answers["POST /environments/"+production+"/deliveries"] = []any{delivered("DEPLOYING", m{"deployment_id": deployment})}
	w.answers["GET /deliveries/"+delivery] = []any{delivered("SUCCESS", nil)}
	w.answers["GET /deployments/"+deployment] = []any{
		deployed("AWAITING_APPROVAL", plan), deployed("AWAITING_APPROVAL", plan), deployed("SUCCESS", nil),
	}
	w.answers["POST /deployments/"+deployment+"/approve"] = []any{m{}}
	w.answers["POST /deployments/"+deployment+"/apply"] = []any{m{}}
	w.expect(0, `"status": "SUCCESS"`, "", "deploy", "production", "--approve", "--json")
	if got := w.sent("POST /deployments/" + deployment + "/approve"); len(got) != 1 || !strings.Contains(got[0], planHash) {
		t.Fatal(got)
	}
	if got := w.sent("POST /environments/" + production + "/deliveries"); got[0] != "{}" {
		t.Fatal(got)
	}
}

func TestATokenThatMayNotApproveSaysSo(t *testing.T) {
	w := newWorld(t)
	w.answers["POST /environments/"+production+"/rollback"] = []any{deployed("QUEUED", nil)}
	w.answers["GET /deployments/"+deployment] = []any{deployed("AWAITING_APPROVAL", plan)}
	w.answers["POST /deployments/"+deployment+"/approve"] = []any{refusal{403, "This token may not approve a deployment here."}}
	w.expect(1, "", "This token may not approve", "rollback", "production", "--to", deployment, "--approve")
	if got := w.sent("POST /environments/" + production + "/rollback"); !strings.Contains(got[0], deployment) {
		t.Fatal(got)
	}
}

func TestTheEndOfADeploymentThatFails(t *testing.T) {
	w := newWorld(t)
	w.answers["POST /environments/"+production+"/deliveries"] = []any{delivered("DEPLOYING", m{"deployment_id": deployment})}
	w.answers["GET /deliveries/"+delivery] = []any{
		delivered("UNDOING", nil), delivered("FAILED", m{"reason": "It did not answer. abcdef0 is out, 1234567 runs again."}),
	}
	broken := step("HEALTH_CHECK", "FAILED")
	broken["error_message"] = "HTTP 502"
	w.answers["GET /deployments/"+deployment] = []any{deployed("FAILED", m{"error_message": "No healthy answer.", "steps": []any{broken}})}
	w.expect(1, "", "1234567 runs again.", "deploy", "production")
	for _, wanted := range []string{"failed   Open the application (1m20s): HTTP 502", "Going back to the release before"} {
		if !strings.Contains(w.err.String(), wanted) {
			t.Errorf("%q is missing:\n%s", wanted, &w.err)
		}
	}
	w.expect(1, "", "The deployment is failed: No healthy answer.", "watch", deployment)
	w.expect(1, `"status": "FAILED"`, "", "watch", deployment, "--json")
	w.answers["POST /environments/"+production+"/deliveries"] = []any{delivered("BLOCKED", m{"reason": "The code needs a database now."})}
	w.expect(1, "", "The code needs a database now.", "deploy", "production")
}

func TestStillRunningIsAnExitCodeOfItsOwn(t *testing.T) {
	w := newWorld(t)
	// all of them first: when the time is up, the server can still be answering the last question
	w.answers["GET /deployments/"+deployment] = []any{deployed("BUILDING", nil)}
	w.answers["POST /environments/"+production+"/deliveries"] = []any{delivered("CHECKING", nil)}
	w.expect(3, "", "still running", "watch", deployment, "--timeout", "30ms")
	w.expect(0, "", "goes to production", "deploy", "production", "--no-wait")
	w.expect(0, delivery, "", "deploy", "production", "--no-wait", "--json")
}

func TestPromotion(t *testing.T) {
	w := newWorld(t)
	w.answers["POST /deployments/"+deployment+"/promote"] = []any{deployed("QUEUED", m{"kind": "promotion"})}
	w.expect(0, "", "Commit abcdef0 goes to production.", "promote", "staging", "production", "--no-wait")
	if got := w.sent("POST /deployments/" + deployment + "/promote"); got[0] != `{"environment_id":"`+production+`"}` {
		t.Fatal(got)
	}
	w.expect(1, "", "nothing runs in production", "promote", "production", "staging")
}

// ───────────────────────── one deployment ─────────────────────────

func TestAPersonApprovesWhatTheySaw(t *testing.T) {
	w := newWorld(t)
	address := "GET /deployments/" + deployment
	w.answers["POST /deployments/"+deployment+"/approve"] = []any{m{}}
	w.answers["POST /deployments/"+deployment+"/apply"] = []any{m{}}
	w.answers[address] = []any{deployed("AWAITING_APPROVAL", plan)}
	w.expect(0, "awaiting approval", "delete aws_sqs_queue.old", "status", deployment)
	w.expect(0, planHash, "", "status", deployment, "--json")
	w.expect(2, "", "Use --yes", "approve", deployment)
	w.in, w.typed = "y\n", true
	w.expect(1, "", "not approved; nothing changed", "approve", deployment)
	if len(w.sent("POST /deployments/"+deployment+"/approve")) != 0 {
		t.Fatal("approved without a yes")
	}
	w.in = "yes\n"
	w.expect(0, "", "Fingerprint: "+planHash, "approve", deployment, "--no-wait")
	w.answers[address] = []any{deployed("AWAITING_APPROVAL", plan), deployed("SUCCESS", nil)}
	w.expect(0, "", "Done.", "approve", deployment, "--yes")
	w.expect(1, "", `the deployment is "success"`, "approve", deployment)
}

func TestSomebodyElseWasFaster(t *testing.T) {
	w := newWorld(t)
	w.answers["POST /deployments/"+deployment+"/apply"] = []any{refusal{409, "It runs already."}}
	approved := with(plan, m{"approval": m{"status": "APPROVED"}})
	w.answers["GET /deployments/"+deployment] = []any{
		deployed("AWAITING_APPROVAL", approved), deployed("AWAITING_APPROVAL", approved), deployed("APPLYING", nil), deployed("SUCCESS", nil),
	}
	w.expect(0, "", "Done.", "watch", deployment)
	w.answers["POST /deployments/"+deployment+"/cancel"] = []any{m{}}
	w.expect(0, "", "It stops.", "cancel", deployment)
}

// ───────────────────────── variables ─────────────────────────

func TestSecretsComeFromStandardInput(t *testing.T) {
	w := newWorld(t)
	address := "/environments/" + production + "/variables"
	found := m{"variables": []any{m{"name": "PORT", "kind": "plain", "plain_value": "8080"}, m{"name": "KEY", "kind": "secret"}},
		"missing": []any{"SMTP_URL"}, "pending": true}
	w.answers["GET "+address] = []any{found}
	w.answers["PUT "+address] = []any{found}
	w.expect(0, "KEY   (secret)", "The code also reads: SMTP_URL", "variables", "production")
	w.in = "-----BEGIN-----\nline two\n"
	w.expect(0, "PORT  8080", "Deploy to use these", "variables", "set", "production", "PORT=8080", "URL=a=b", "--secret", "KEY")
	want := `{"remove":[],"set":[{"name":"PORT","kind":"plain","value":"8080"},{"name":"URL","kind":"plain","value":"a=b"},` +
		`{"name":"KEY","kind":"secret","value":"-----BEGIN-----\nline two"}]}`
	if got := w.sent("PUT " + address); got[0] != want {
		t.Fatalf("%s", got[0])
	}
	if strings.Contains(w.out.String()+w.err.String(), "BEGIN") {
		t.Fatal("the secret is on the screen")
	}
	w.expect(0, "", "", "variables", "unset", "production", "OLD")
	if got := w.sent("PUT " + address); got[1] != `{"remove":["OLD"],"set":[]}` {
		t.Fatal(got[1])
	}
	w.expect(2, "", "stays out of the shell's history", "variables", "set", "production", "KEY")
	w.expect(2, "", "only the name", "variables", "set", "production", "--secret", "KEY=abc")
	w.expect(2, "", "at least one", "variables", "set", "production")
	w.in = strings.Repeat("x", 17_000)
	w.expect(1, "", "too long", "variables", "set", "production", "--secret", "KEY")
}

// ───────────────────────── logs ─────────────────────────

func said(at int, words string) m {
	return m{"at": time.Unix(int64(at), 0).UTC(), "service": "web", "copy_id": "a1", "text": words}
}

func reading(more bool, lines ...any) m {
	return m{"state": "DONE", "logs": m{"lines": lines, "more": more}}
}

func TestWhatAnApplicationWrote(t *testing.T) {
	w := newWorld(t)
	route := "POST /environments/" + staging + "/logs"
	w.answers[route] = []any{reading(true, said(1, "started"), said(2, "\x1b[31mred\x07"))}
	w.expect(done, "web started\n", "There are more", "logs", "demo-shop/staging", "--service", "web", "--search", "a b", "--since", "15m")
	if strings.ContainsAny(w.out.String(), "\x1b\x07") {
		t.Errorf("a line reached the terminal with its control characters: %q", &w.out)
	}
	var asked m
	if err := json.Unmarshal([]byte(w.sent(route)[0]), &asked); err != nil {
		t.Fatal(err)
	}
	since, err := time.Parse(time.RFC3339, asked["since"].(string))
	if err != nil || time.Since(since).Round(time.Minute) != 15*time.Minute || asked["service"] != "web" || asked["search"] != "a b" {
		t.Errorf("%v %v", asked, err)
	}
	w.expect(done, `"text":"started"`, "", "logs", "demo-shop/staging", "--json")
	w.answers[route] = []any{reading(false)}
	w.expect(done, "", "Nothing was written", "logs", "demo-shop/staging")
	w.expect(misused, "", "--since", "logs", "demo-shop/staging", "--since", "0s")
}

func TestAServerTakesAMoment(t *testing.T) {
	w := newWorld(t)
	w.answers["POST /environments/"+staging+"/logs"] = []any{m{"state": "WAITING", "id": delivery}}
	w.answers["GET /readings/"+delivery] = []any{
		m{"state": "WAITING", "id": delivery}, reading(false, said(1, "hello")),
		m{"state": "FAILED", "message": "The server did not answer."},
	}
	w.expect(done, "web hello", "", "logs", "demo-shop/staging")
	w.expect(failed, "", "did not answer", "logs", "demo-shop/staging")
}

func TestFollowingShowsEachLineOnce(t *testing.T) {
	w := newWorld(t)
	route := "POST /environments/" + staging + "/logs"
	w.answers[route] = []any{
		reading(false, said(1, "one"), said(2, "two")),
		reading(false, said(2, "two"), said(2, "three")),
		reading(false),
		reading(false, said(2, "two"), said(2, "three"), said(3, "four")),
		refusal{409, "Nothing runs in this environment yet."},
	}
	w.expect(failed, "", "Nothing runs", "logs", "demo-shop/staging", "--follow")
	var words []string
	for line := range strings.Lines(w.out.String()) {
		words = append(words, strings.Fields(line)[3])
	}
	if strings.Join(words, " ") != "one two three four" {
		t.Errorf("%v", words)
	}
	if last := w.sent(route)[4]; !strings.Contains(last, `"since":"1970-01-01T00:00:03Z"`) {
		t.Error(last)
	}
}
