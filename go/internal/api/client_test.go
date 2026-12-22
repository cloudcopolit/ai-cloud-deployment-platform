package api

import (
	"context"
	"errors"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

func newClient(t *testing.T, handler http.HandlerFunc) (*Client, *[]time.Duration) {
	t.Helper()
	server := httptest.NewServer(handler)
	t.Cleanup(server.Close)
	client, err := New(server.URL+"/", "cpt_test", "1.2.3")
	if err != nil {
		t.Fatal(err)
	}
	var waits []time.Duration
	client.Pause = func(_ context.Context, d time.Duration) error {
		waits = append(waits, d)
		return nil
	}
	return client, &waits
}

func TestTheTokenIsNotSentInTheClear(t *testing.T) {
	for address, ok := range map[string]bool{
		"https://api.example.com":  true,
		"http://localhost:8000":    true,
		"http://127.0.0.1:8000":    true,
		"http://[::1]:8000":        true,
		"http://api.example.com":   false,
		"http://localhost.evil.io": false,
		"ftp://api.example.com":    false,
		"api.example.com":          false,
		"":                         false,
	} {
		if _, err := New(address, "cpt_x", "dev"); (err == nil) != ok {
			t.Errorf("New(%q): %v", address, err)
		}
	}
}

func TestReadsAreRepeatedAndWritesAreNot(t *testing.T) {
	calls := 0
	client, waits := newClient(t, func(w http.ResponseWriter, r *http.Request) {
		calls++
		if r.Header.Get("Authorization") != "Bearer cpt_test" || r.Header.Get("User-Agent") != "cloudpilot-cli/1.2.3" {
			t.Errorf("unexpected headers: %v", r.Header)
		}
		if calls < 3 {
			w.Header().Set("Retry-After", "7")
			w.WriteHeader(http.StatusServiceUnavailable)
			return
		}
		_, _ = w.Write([]byte(`{"id": "u1", "name": "Mona"}`))
	})
	me, err := client.Me(context.Background())
	if err != nil || *me.Name != "Mona" || calls != 3 {
		t.Fatalf("%+v, %v after %d calls", me, err, calls)
	}
	if len(*waits) != 2 || (*waits)[0] != 7*time.Second {
		t.Fatalf("waited %v", *waits)
	}
	calls = 0
	if err := client.Cancel(context.Background(), "d1"); err == nil || calls != 1 {
		t.Fatalf("%v after %d calls", err, calls)
	}
}

func TestARefusalSpeaksInTheWordsOfTheAPI(t *testing.T) {
	answer := `{"error": {"code": "FORBIDDEN", "message": "Your role (viewer) may not plan a deployment here."}}`
	status := http.StatusForbidden
	client, waits := newClient(t, func(w http.ResponseWriter, _ *http.Request) {
		w.WriteHeader(status)
		_, _ = w.Write([]byte(answer))
	})
	_, err := client.Projects(context.Background())
	var refused *Error
	if !errors.As(err, &refused) || refused.Code != "FORBIDDEN" || !strings.Contains(err.Error(), "viewer") {
		t.Fatal(err)
	}
	answer, status = "<html>proxy</html>", http.StatusTeapot
	if _, err := client.Projects(context.Background()); err == nil || err.Error() != "CloudPilot answered with HTTP 418." {
		t.Fatal(err)
	}
	answer, status = "not json", http.StatusOK
	if _, err := client.Projects(context.Background()); err == nil || !strings.Contains(err.Error(), "expects") {
		t.Fatal(err)
	}
	if len(*waits) != 0 {
		t.Fatal("none of these gets better by waiting")
	}
}

func TestARedirectDoesNotTakeTheTokenElsewhere(t *testing.T) {
	thief := httptest.NewServer(http.HandlerFunc(func(http.ResponseWriter, *http.Request) { t.Error("followed") }))
	defer thief.Close()
	client, _ := newClient(t, func(w http.ResponseWriter, r *http.Request) {
		http.Redirect(w, r, thief.URL, http.StatusTemporaryRedirect)
	})
	if _, err := client.Me(context.Background()); err == nil {
		t.Fatal("a redirect is not an answer")
	}
}

func TestNobodyThere(t *testing.T) {
	client, waits := newClient(t, func(http.ResponseWriter, *http.Request) {})
	client.base = "http://127.0.0.1:1"
	_, err := client.Me(context.Background())
	if err == nil || !strings.HasPrefix(err.Error(), "CloudPilot does not answer at http://127.0.0.1:1") {
		t.Fatal(err)
	}
	if len(*waits) != attempts-1 {
		t.Fatalf("waited %v", *waits)
	}
	ctx, stop := context.WithCancel(context.Background())
	stop()
	if _, err := client.Me(ctx); !errors.Is(err, context.Canceled) {
		t.Fatal(err)
	}
	if err := Sleep(ctx, time.Hour); !errors.Is(err, context.Canceled) {
		t.Fatal(err)
	}
}
