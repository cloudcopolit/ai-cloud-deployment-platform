//go:build docker

package agent

// Two servers on one machine: the second one is another Docker, with networks of its own, that
// reaches the first one through the address of this machine.

import (
	"bytes"
	"context"
	"crypto/ed25519"
	"fmt"
	"io"
	"log/slog"
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

const bridgePort = 17443

// secondDocker starts another Docker daemon and returns how to talk to it.
func secondDocker(t *testing.T) string {
	t.Helper()
	folder, err := os.MkdirTemp("/var/tmp", "docker2-") // not on tmpfs, not on an overlay
	if err != nil {
		t.Fatal(err)
	}
	socket := "unix://" + folder + "/docker.sock"
	log, err := os.Create(folder + "/log")
	if err != nil {
		t.Fatal(err)
	}
	daemon := exec.Command("dockerd", "--host", socket, "--data-root", folder+"/data", "--exec-root", folder+"/exec",
		"--pidfile", folder+"/pid", "--iptables=false", "--ip6tables=false", "--bip", "10.201.0.1/24",
		// where both share one containerd, as on GitHub's machines, neither sees what the other has
		"--containerd-namespace", "second", "--containerd-plugins-namespace", "second-plugins",
		"--default-address-pool", "base=10.202.0.0/16,size=24")
	daemon.Stdout, daemon.Stderr = log, log
	if err := daemon.Start(); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		_ = daemon.Process.Signal(os.Interrupt)
		_ = daemon.Wait()
		_ = exec.Command("umount", "--recursive", "--quiet", folder+"/data").Run()
		_ = os.RemoveAll(folder)
	})
	// the first Docker lets nothing through that is not its own, not even inside one network
	rule := []string{"FORWARD", "-s", "10.202.0.0/16", "-j", "ACCEPT"}
	if out, err := exec.Command("iptables", append([]string{"-I"}, rule...)...).CombinedOutput(); err != nil {
		t.Fatalf("%v: %s", err, out)
	}
	t.Cleanup(func() { _ = exec.Command("iptables", append([]string{"-D"}, rule...)...).Run() })
	for range 60 {
		if exec.Command("docker", "--host", socket, "version").Run() == nil {
			return socket
		}
		time.Sleep(500 * time.Millisecond)
	}
	raw, _ := os.ReadFile(folder + "/log")
	t.Fatalf("the second Docker did not start: %s", tail(string(raw)))
	return ""
}

// ownAddress is where containers of the second Docker find this machine.
func ownAddress(t *testing.T) string {
	t.Helper()
	bridge, err := net.InterfaceByName("docker0")
	if err != nil {
		t.Fatal(err)
	}
	all, err := bridge.Addrs()
	if err != nil {
		t.Fatal(err)
	}
	for _, one := range all {
		if network, ok := one.(*net.IPNet); ok && network.IP.To4() != nil {
			return network.IP.String()
		}
	}
	t.Fatal("docker0 has no address")
	return ""
}

func programOf(t *testing.T) []byte {
	t.Helper()
	target := filepath.Join(t.TempDir(), "cloudpilot-agent")
	build := exec.Command("go", "build", "-o", target, "../../cmd/cloudpilot-agent")
	build.Env = append(os.Environ(), "CGO_ENABLED=0")
	if out, err := build.CombinedOutput(); err != nil {
		t.Fatalf("%v: %s", err, out)
	}
	raw, err := os.ReadFile(target)
	if err != nil {
		t.Fatal(err)
	}
	return raw
}

// two is a scene with a second server.
type two struct {
	*scene
	second *Agent
	other  *control
	socket string
	refuse string // a docker command that does not work on the second server
}

func newTwo(t *testing.T) *two {
	s := newScene(t)
	w := &two{scene: s, other: newControl(t), socket: secondDocker(t)}
	host := NewHost()
	host.root = t.TempDir()
	host.run = func(ctx context.Context, in io.Reader, out io.Writer, name string, args ...string) error {
		if w.refuse != "" && strings.HasPrefix(strings.Join(args, " "), w.refuse) {
			return &Failure{Program: name, Log: []string{"it broke on purpose"}, Err: fmt.Errorf("exit status 1")}
		}
		if name == "docker" {
			args = append([]string{"--host", w.socket}, args...)
		}
		return start(ctx, in, out, name, args...)
	}
	w.other.id = "s2"
	program := programOf(t)
	for _, h := range []*Host{host, s.agent.host} {
		if err := writeFile(filepath.Join(h.root, programFile), program, 0o755); err != nil {
			t.Fatal(err)
		}
	}
	w.second = New(host, w.other.identity(), "test", slog.New(slog.NewTextHandler(io.Discard, nil)))
	// a machine without a registry gives its images to the second Docker by hand
	if os.Getenv("AGENT_TEST_PROXY") != "" {
		name, _, _ := strings.Cut(s.plan.ProxyImage, "@")
		copyOver := fmt.Sprintf("docker save %s | docker --host %s load", name, w.socket)
		if out, err := exec.Command("sh", "-c", copyOver).CombinedOutput(); err != nil {
			t.Fatalf("%v: %s", err, out)
		}
	}
	t.Cleanup(func() { host.destroy(context.Background(), testApp, false, func(StepReport) {}) })
	s.plan.Version = 2
	s.plan.Fleet = &Fleet{
		Port:   bridgePort,
		Main:   FleetServer{ID: s.agent.id.ServerID, Name: "web-1", Key: publicOf(s.agent.id), Address: ownAddress(t)},
		Others: []FleetServer{{ID: "s2", Name: "web-2", Key: publicOf(w.second.id)}},
	}
	return w
}

func publicOf(id *Identity) []byte { return id.signer().Public().(ed25519.PublicKey) }

// ship deploys on both servers at the same time.
func (w *two) ship(version, dockerfile string) (first, second Outcome) {
	w.Helper()
	ended := make(chan Outcome, 1)
	w.scene.prepare(version, dockerfile)
	w.other.deploy(&w.plan)
	go func() {
		ctx, stop := context.WithTimeout(context.Background(), 8*time.Minute)
		defer stop()
		_, _ = w.second.once(ctx)
		outcome, _ := w.other.last()
		ended <- outcome
	}()
	first, _ = w.work()
	return first, <-ended
}

func (w *two) there(args ...string) string {
	w.Helper()
	out, err := w.second.host.docker(context.Background(), args...)
	if err != nil {
		w.Fatal(err, logOf(err))
	}
	return out
}

// whoAnswers sends many visitors at a time and counts the copies that answered.
func (w *two) whoAnswers(visitors int) map[string]int {
	w.Helper()
	names := make(chan string, visitors)
	for range visitors {
		go func() {
			status, name := w.get("/who")
			if status != http.StatusOK {
				name = fmt.Sprintf("HTTP %d %s", status, name)
			}
			names <- name
		}()
	}
	seen := map[string]int{}
	for range visitors {
		seen[<-names]++
	}
	return seen
}

func TestOneEnvironmentOnTwoServers(t *testing.T) {
	w := newTwo(t)
	w.plan.Services[0].Copies = 2
	w.plan.Services = append(w.plan.Services, Service{Name: "worker", Command: []string{"/server", "work"}, CPUs: 0.2, MemoryMB: 64, Copies: 1})
	first, second := w.ship("one", goodImage)
	if !first.OK || !second.OK {
		t.Fatalf("%+v\n%+v", first, second)
	}
	if seen := w.whoAnswers(60); len(seen) < 3 {
		t.Errorf("two copies on each server answer, not %v", seen)
	}
	// on the second server: two copies and the bridge; no data store, no worker, no port
	if all := w.there("ps", "--format", "{{.Names}} {{.Ports}}"); strings.Count(all, "\n") != 2 || strings.Contains(all, "worker") || strings.Contains(all, "0.0.0.0") {
		t.Errorf("\n%s", all)
	}
	id := strings.Fields(w.there("ps", "--quiet", "--filter", "label="+labelService+"=web"))[0]
	address := w.there("inspect", "--format", `{{(index .NetworkSettings.Networks "`+testApp+`").IPAddress}}`, id)
	for path, wanted := range map[string]string{"/database": "reachable", "/cache": "PONG", "/env/APP_URL": w.plan.Site.URL} {
		res, err := http.Get("http://" + net.JoinHostPort(address, "8080") + path)
		if err != nil {
			t.Fatal(err)
		}
		said, _ := io.ReadAll(res.Body)
		res.Body.Close()
		if strings.TrimSpace(string(said)) != wanted {
			t.Errorf("the second server says %q to %s", said, path)
		}
	}

	// the next version comes everywhere at once, and nobody notices
	watched, stop := make(chan string, 1), make(chan struct{})
	go func() {
		for {
			select {
			case <-stop:
				watched <- ""
				return
			case <-time.After(20 * time.Millisecond):
				if status, body := w.get("/version"); status != http.StatusOK {
					watched <- fmt.Sprintf("HTTP %d %s", status, body)
					return
				}
			}
		}
	}()
	first, second = w.ship("two", goodImage)
	close(stop)
	if problem := <-watched; problem != "" {
		t.Errorf("a visitor saw: %s", problem)
	}
	if !first.OK || !second.OK {
		t.Fatalf("%+v\n%+v", first, second)
	}
	for range 20 {
		w.expect("/version", "two")
	}
	if all := w.there("ps", "--all", "--quiet", "--filter", "label="+labelService+"=web"); strings.Count(all, "\n") != 1 {
		t.Errorf("the old copies are still there:\n%s", all)
	}

	// what does not work on one of them comes to none
	w.refuse = "load"
	first, second = w.ship("three", goodImage)
	w.refuse = ""
	if first.OK || second.OK || first.Code != "OTHER_SERVER_FAILED" || !strings.Contains(first.Message, "web-2: the image of web did not arrive") {
		t.Fatalf("%+v\n%+v", first, second)
	}
	for range 20 {
		w.expect("/version", "two")
	}
	if seen := w.whoAnswers(60); len(seen) < 3 {
		t.Errorf("%v", seen)
	}

	// a server that dies is left out
	w.there("kill", bridgeName(testApp)+"-bridge-1")
	time.Sleep(time.Second)
	for range 40 {
		w.expect("/version", "two")
	}
	w.there("start", bridgeName(testApp)+"-bridge-1")
	deadline := time.Now().Add(time.Minute)
	for len(w.whoAnswers(60)) < 3 {
		if time.Now().After(deadline) {
			t.Fatal("the second server does not come back")
		}
		time.Sleep(time.Second)
	}

	// back to one server, and then to none
	fleet := w.plan.Fleet
	w.plan.Fleet, w.plan.Version = nil, 1
	w.succeed(w.scene.ship("four", goodImage))
	if seen := w.whoAnswers(40); len(seen) > 2 {
		t.Errorf("%v", seen)
	}
	if strings.Contains(w.containers(), "bridge") {
		t.Error("the bridge is still there")
	}
	w.plan.Fleet, w.plan.Version = fleet, 2
	gone := w.second.host.destroy(context.Background(), testApp, false, func(StepReport) {})
	if !gone.OK || len(w.second.host.leftovers(context.Background(), testApp)) != 0 {
		t.Errorf("%+v", gone)
	}
}

func TestACopyMoreWhenItIsBusy(t *testing.T) {
	s := newScene(t)
	s.plan.Database, s.plan.Cache = nil, nil
	s.plan.Services[0].Most = 3
	s.succeed(s.ship("one", goodImage))
	ctx := context.Background()
	var said bytes.Buffer
	watch := &watcher{host: s.agent.host, tell: func(what string, about ...any) { fmt.Fprintln(&said, what, about) }}
	busy := sample{Apps: map[string]appSample{testApp: {Services: map[string]usage{"web": {CPU: 95, Copies: 1, Wanted: 1}}}}}
	watch.recent = []sample{busy, busy}
	watch.scale(ctx)
	if n, err := s.agent.host.runningCopies(ctx, testApp, s.plan.Release, "web"); err != nil || n != 2 {
		t.Fatal(n, err, said.String())
	}
	s.expect("/version", "one")
	// a new version starts with as many as the busy one has
	s.succeed(s.ship("two", goodImage))
	if n, _ := s.agent.host.runningCopies(ctx, testApp, s.plan.Release, "web"); n != 2 {
		t.Error(n)
	}
	// nobody comes any more
	calm := sample{Apps: map[string]appSample{testApp: {Services: map[string]usage{"web": {CPU: 1, Copies: 2, Wanted: 2}}}}}
	watch.recent, watch.scaled = nil, nil
	for range calmFor {
		watch.recent = append(watch.recent, calm)
	}
	watch.scale(ctx)
	if n, _ := s.agent.host.runningCopies(ctx, testApp, s.plan.Release, "web"); n != 1 {
		t.Error(n, said.String())
	}
	s.expect("/version", "two")
}
