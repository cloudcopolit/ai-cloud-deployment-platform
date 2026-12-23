package cli

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

// github is the address a job asks who it is.
func github(t *testing.T, w *world, status int, answer any) *http.Request {
	t.Helper()
	asked := new(http.Request)
	server := httptest.NewServer(http.HandlerFunc(func(res http.ResponseWriter, req *http.Request) {
		*asked = *req
		res.WriteHeader(status)
		_ = json.NewEncoder(res).Encode(answer)
	}))
	t.Cleanup(server.Close)
	delete(w.env, "CLOUDPILOT_TOKEN")
	w.env["GITHUB_ACTIONS"] = "true"
	w.env["ACTIONS_ID_TOKEN_REQUEST_URL"] = server.URL + "/token?api-version=2.0"
	w.env["ACTIONS_ID_TOKEN_REQUEST_TOKEN"] = "proof"
	return asked
}

func TestAJobOnGitHubNeedsNoToken(t *testing.T) {
	w := newWorld(t)
	asked := github(t, w, 200, m{"value": "signed-by-github"})
	w.answers["POST /pipelines/sign-in"] = []any{m{"token": "cpt_one_hour"}}
	w.answers["POST /environments/"+staging+"/deliveries"] = []any{m{"id": delivery, "commit_sha": sha, "branch": "main", "commit_message": "Faster"}}
	w.expect(0, "", "goes to staging", "deploy", "demo-shop/staging", "--no-wait")
	if asked.URL.Query().Get("audience") != w.url || asked.URL.Query().Get("api-version") != "2.0" {
		t.Error(asked.URL)
	}
	if asked.Header.Get("Authorization") != "Bearer proof" {
		t.Error("it did not show its own token to GitHub")
	}
	if got := w.sent("POST /pipelines/sign-in"); len(got) != 1 || !strings.Contains(got[0], `"environment":"demo-shop/staging"`) || !strings.Contains(got[0], "signed-by-github") {
		t.Error(got)
	}
	if strings.Contains(w.out.String()+w.err.String(), "cpt_one_hour") {
		t.Error("the key stands in the log of the job")
	}
}

func TestAJobOnGitLabBringsWhatGitLabSigned(t *testing.T) {
	w := newWorld(t)
	delete(w.env, "CLOUDPILOT_TOKEN")
	w.env["CLOUDPILOT_ID_TOKEN"] = "signed-by-gitlab"
	w.answers["POST /pipelines/sign-in"] = []any{m{"token": "cpt_one_hour"}}
	w.answers["POST /environments/"+staging+"/deliveries"] = []any{m{"id": delivery, "commit_sha": sha, "branch": "main", "commit_message": "Faster"}}
	w.expect(0, "", "goes to staging", "deploy", "demo-shop/staging", "--no-wait")
	if got := w.sent("POST /pipelines/sign-in"); len(got) != 1 || !strings.Contains(got[0], "signed-by-gitlab") {
		t.Error(got)
	}
}

func TestAJobThatCannotSayWhoItIs(t *testing.T) {
	w := newWorld(t)
	github(t, w, 200, m{})
	w.expect(1, "", "did not say who this job is", "deploy", "demo-shop/staging")
	github(t, w, 403, m{"value": "x"})
	w.expect(1, "", "HTTP 403", "rollback", "demo-shop/staging")
	w.env["ACTIONS_ID_TOKEN_REQUEST_URL"] = "http://github.example.com/token"
	w.expect(1, "", "https://", "promote", "demo-shop/staging", "demo-shop/production")
	delete(w.env, "ACTIONS_ID_TOKEN_REQUEST_URL")
	w.expect(1, "", "id-token: write", "deploy", "demo-shop/staging")

	github(t, w, 200, m{"value": "signed"})
	w.answers["POST /pipelines/sign-in"] = []any{refusal{403, "Nobody allowed acme/shop."}}
	w.expect(1, "", "Nobody allowed acme/shop.", "deploy", "demo-shop/staging")

	// what was set by hand goes first, and outside of a job nothing is asked
	w.env["CLOUDPILOT_TOKEN"] = "cpt_test"
	w.expect(0, "production", "", "environments")
	delete(w.env, "CLOUDPILOT_TOKEN")
	delete(w.env, "GITHUB_ACTIONS")
	w.expect(1, "", "not signed in", "deploy", "demo-shop/staging")
}
