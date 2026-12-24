package bridge

import (
	"bufio"
	"bytes"
	"context"
	"crypto/ed25519"
	"crypto/rand"
	"crypto/sha256"
	"errors"
	"fmt"
	"io"
	"log/slog"
	"net"
	"net/http"
	"os"
	"strings"
	"sync"
	"testing"
	"time"
)

const app, other = "cp-0b8f7f0e", "cp-ffffffff"

type server struct {
	t      *testing.T
	id     string
	key    ed25519.PrivateKey
	folder Folder
}

func newServer(t *testing.T, id string) *server {
	t.Helper()
	_, key, err := ed25519.GenerateKey(rand.Reader)
	if err != nil {
		t.Fatal(err)
	}
	s := &server{t, id, key, Folder(t.TempDir())}
	s.ok(s.folder.EnsureKeys(key, id, app))
	return s
}

func (s *server) ok(err error) {
	s.t.Helper()
	if err != nil {
		s.t.Fatal(err)
	}
}

func (s *server) peer() Peer {
	return Peer{ID: s.id, Name: "name of " + s.id, Key: s.key.Public().(ed25519.PublicKey)}
}

func (s *server) configure(c Config) { s.t.Helper(); s.ok(s.folder.Configure(c)) }

func quiet() *slog.Logger { return slog.New(slog.NewTextHandler(io.Discard, nil)) }

// pair is a main server and another one that calls it.
type pair struct {
	*testing.T
	main, other *server
	address     string
	settings    Config // of the main server
	calls       Config // of the other one
	stopOther   context.CancelFunc
}

func newPair(t *testing.T, copies ...Copy) *pair {
	t.Helper()
	p := &pair{T: t, main: newServer(t, "one"), other: newServer(t, "two")}
	listener, err := net.Listen("tcp", "127.0.0.1:0")
	p.main.ok(err)
	p.address = listener.Addr().String()
	p.settings = Config{App: app, Peers: []Peer{p.other.peer()}, Entrances: []Entrance{{18200, "two", "api"}, {18201, "two", "web"}}, Serving: "r1"}
	p.main.configure(p.settings)
	main := p.main.peer()
	p.calls = Config{App: app, Main: &main, Address: p.address, Copies: copies}
	p.other.configure(p.calls)
	ctx, stop := context.WithCancel(context.Background())
	var ended sync.WaitGroup
	ended.Add(2)
	go func() { defer ended.Done(); _ = answer(ctx, p.main.folder, quiet(), listener) }()
	otherCtx, stopOther := context.WithCancel(ctx)
	p.stopOther = stopOther
	go func() { defer ended.Done(); _ = Run(otherCtx, p.other.folder, quiet()) }()
	t.Cleanup(func() { stop(); ended.Wait() })
	return p
}

func (p *pair) eventually(what string, is func() bool) {
	p.Helper()
	for range 200 {
		if is() {
			return
		}
		time.Sleep(50 * time.Millisecond)
	}
	p.Fatalf("it never happened: %s", what)
}

// website answers with its name, and with whatever it was sent.
func website(t *testing.T, name string) string {
	t.Helper()
	listener, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	site := &http.Server{Handler: http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("X-Name", name)
		sent, _ := io.ReadAll(r.Body)
		_, _ = w.Write(sent)
	})}
	go func() { _ = site.Serve(listener) }()
	t.Cleanup(func() { _ = site.Close() })
	return listener.Addr().String()
}

func (p *pair) visit(client *http.Client, service int, body []byte) (string, []byte, error) {
	res, err := client.Post(fmt.Sprintf("http://127.0.0.1:%d", 18200+service), "", bytes.NewReader(body))
	if err != nil {
		return "", nil, err
	}
	defer res.Body.Close()
	back, err := io.ReadAll(res.Body)
	return res.Header.Get("X-Name"), back, err
}

func TestVisitorsReachTheCopiesOfAnotherServer(t *testing.T) {
	old, web := website(t, "old"), website(t, "new")
	p := newPair(t, Copy{"r1", "web", old})
	client := &http.Client{Timeout: 20 * time.Second}
	p.eventually("a way to the copy", func() bool { _, _, err := p.visit(client, 1, nil); return err == nil })
	// the visit took the connection that waited; the next one is on its way
	p.eventually("the agent learns that somebody waits", func() bool { return p.main.folder.Waiting("two", "r1", "web") > 0 })
	if _, _, err := p.visit(client, 0, nil); err == nil {
		t.Error("a port is open for a service that has no copy there")
	}

	// many at once, and what they send arrives as it was
	var all sync.WaitGroup
	problems := make(chan error, 200)
	for i := range 200 {
		all.Add(1)
		go func() {
			defer all.Done()
			body := make([]byte, 50_000+i)
			_, _ = rand.Read(body)
			name, back, err := p.visit(client, 1, body)
			if err != nil || name != "old" || !bytes.Equal(back, body) {
				problems <- fmt.Errorf("%s, %d of %d bytes: %v", name, len(back), len(body), err)
			}
		}()
	}
	all.Wait()
	close(problems)
	for problem := range problems {
		t.Error(problem)
	}

	// the next release stands next to it, and gets visitors when the main server says so
	p.calls.Copies = append(p.calls.Copies, Copy{"r2", "web", web})
	p.other.configure(p.calls)
	p.eventually("the new release waits", func() bool { return p.main.folder.Waiting("two", "r2", "web") >= fewestReady })
	client.CloseIdleConnections()
	if name, _, err := p.visit(client, 1, nil); name != "old" {
		t.Fatal(name, err)
	}
	p.settings.Next = "r2" // the agent looks at it through a door of its own first
	p.main.configure(p.settings)
	p.eventually("a look at the new release", func() bool { name, _, _ := p.visit(client, NextDoor+1, nil); return name == "new" })
	if name, _, err := p.visit(client, 1, nil); name != "old" {
		t.Fatal(name, err)
	}
	p.settings.Serving = "r2"
	p.main.configure(p.settings)
	p.eventually("the new release has the visitors", func() bool {
		client.CloseIdleConnections()
		name, _, err := p.visit(client, 1, nil)
		if err != nil {
			t.Fatal("a visitor got nothing: ", err)
		}
		return name == "new"
	})

	// a server that goes away takes its port with it, so that the proxy sees it
	p.stopOther()
	client.CloseIdleConnections()
	p.eventually("the port is closed", func() bool {
		_, err := net.DialTimeout("tcp", "127.0.0.1:18201", time.Second)
		return err != nil
	})
}

func TestCopiesReachTheDataStoresAndNothingElse(t *testing.T) {
	database, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer database.Close()
	go func() {
		for {
			conn, err := database.Accept()
			if err != nil {
				return
			}
			go func() { // answers when the question is complete
				asked, _ := io.ReadAll(conn)
				fmt.Fprintf(conn, "%x", sha256.Sum256(asked))
				conn.Close()
			}()
		}
	}()
	p := newPair(t)
	p.settings.Stores = map[string]string{"database": database.Addr().String()}
	p.main.configure(p.settings)
	free, _ := net.Listen("tcp", "127.0.0.1:0")
	here := free.Addr().String()
	free.Close()
	p.calls.Listen = map[string]string{"database": here}
	p.other.configure(p.calls)

	question := bytes.Repeat([]byte("SELECT 1;"), 100_000)
	wanted := fmt.Sprintf("%x", sha256.Sum256(question))
	p.eventually("an answer of the database", func() bool {
		conn, err := net.Dial("tcp", here)
		if err != nil {
			return false
		}
		defer conn.Close()
		if _, err := conn.Write(question); err != nil {
			return false
		}
		_ = conn.(*net.TCPConn).CloseWrite()
		said, _ := io.ReadAll(conn)
		return string(said) == wanted
	})
	if _, _, err := p.other.folder.Caller().dial(context.Background(), ask{Want: "store", Name: "ssh"}); err == nil || !strings.Contains(err.Error(), "has no ssh") {
		t.Error(err)
	}
}

func TestAReleaseIsHandedOver(t *testing.T) {
	p := newPair(t)
	ctx, caller := context.Background(), p.other.folder.Caller()
	offer, err := caller.Offer(ctx, "r2")
	if err != nil || offer.State != Wait {
		t.Fatal(offer, err)
	}
	image := make([]byte, 3<<20)
	_, _ = rand.Read(image)
	p.main.ok(os.MkdirAll(string(p.main.folder)+"/images", 0o700))
	p.main.ok(os.WriteFile(p.main.folder.Image("web.tar"), image, 0o600))
	p.main.ok(os.WriteFile(p.main.folder.Image("secret.tar"), image, 0o600))
	p.main.ok(p.main.folder.Offers("r2", Offer{State: Ready, Environment: map[string]string{"A": "b\nc"}, Images: []Image{{"cloudpilot/web:1", "web.tar"}}}))
	if offer, err = caller.Offer(ctx, "r2"); err != nil || offer.State != Ready || offer.Environment["A"] != "b\nc" {
		t.Fatal(offer, err)
	}
	file, err := caller.Image(ctx, "r2", "web.tar")
	p.main.ok(err)
	got, err := io.ReadAll(file)
	if err != nil || !bytes.Equal(got, image) {
		t.Fatal(len(got), err)
	}
	file.Close()
	for _, wrong := range []string{"secret.tar", "../keys.json", "", "offers/r2.json"} {
		if _, err := caller.Image(ctx, "r2", wrong); err == nil {
			t.Errorf("%q was given out", wrong)
		}
	}
	for _, wrong := range []string{"../config", "", "a/b"} {
		if _, err := caller.Offer(ctx, wrong); err == nil {
			t.Errorf("%q was read", wrong)
		}
	}
	if word, err := p.main.folder.Said("r2", "two"); word != nil || err != nil {
		t.Fatal(word, err)
	}
	p.main.ok(caller.Say(ctx, "r2", Word{Message: "it did not start"}))
	word, err := p.main.folder.Said("r2", "two")
	if err != nil || word.OK || word.Message != "it did not start" {
		t.Fatal(word, err)
	}
}

func TestOnlyServersOfThePlanAreLetIn(t *testing.T) {
	p := newPair(t, Copy{"r1", "web", website(t, "x")})
	ctx := context.Background()
	refused := func(why string, folder Folder) {
		t.Helper()
		if _, err := folder.Caller().Offer(ctx, "r1"); err == nil {
			t.Errorf("%s was let in", why)
		}
	}
	// a stranger with the same number, a key of another environment, a main server that is not ours
	stranger := newServer(t, "two")
	stranger.configure(p.calls)
	refused("a stranger", stranger.folder)

	elsewhere := &server{t, "two", p.other.key, Folder(t.TempDir())}
	elsewhere.ok(elsewhere.folder.EnsureKeys(p.other.key, "two", other))
	calls := p.calls
	calls.App = other
	elsewhere.configure(calls)
	refused("a call for another environment", elsewhere.folder)

	misled := &server{t, "two", p.other.key, Folder(t.TempDir())}
	misled.ok(misled.folder.EnsureKeys(p.other.key, "two", app))
	calls = p.calls
	impostor := stranger.peer()
	calls.Main = &impostor
	misled.configure(calls)
	refused("the wrong main server", misled.folder)

	// without any certificate
	conn, err := net.Dial("tcp", p.address)
	if err != nil {
		t.Fatal(err)
	}
	fmt.Fprint(conn, "GET / HTTP/1.1\r\n\r\n")
	_ = conn.SetReadDeadline(time.Now().Add(5 * time.Second))
	if said, _ := bufio.NewReader(conn).ReadString('\n'); strings.Contains(said, "HTTP") {
		t.Error(said)
	}

	// one that is taken out of the plan is hung up on, also where it was connected before
	client := &http.Client{Timeout: 5 * time.Second}
	p.eventually("a way to the copy", func() bool { _, _, err := p.visit(client, 1, nil); return err == nil })
	p.settings.Peers = nil
	p.main.configure(p.settings)
	p.eventually("nobody waits any more", func() bool { return p.main.folder.Waiting("two", "r1", "web") == 0 })
	refused("a server that was taken out", p.other.folder)
}

func TestWhatIsWrongIsSaidInWords(t *testing.T) {
	alone := newServer(t, "two")
	main := newServer(t, "one").peer()
	alone.configure(Config{App: app, Main: &main, Address: "127.0.0.1:1"})
	_, err := alone.folder.Caller().Offer(context.Background(), "r1")
	if err == nil || err.Error() != "name of one does not answer at 127.0.0.1:1: is this port open for this server?" {
		t.Error(err)
	}
	if err := Run(context.Background(), Folder(t.TempDir()), quiet()); !errors.Is(err, os.ErrNotExist) {
		t.Error(err)
	}
	if err := alone.folder.EnsureKeys(alone.key, "two", app); err != nil { // they stay the same
		t.Error(err)
	}
}
