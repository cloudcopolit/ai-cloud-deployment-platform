package agent

import (
	"archive/tar"
	"bytes"
	"compress/gzip"
	"context"
	"crypto/ecdsa"
	"crypto/rand"
	"crypto/sha256"
	"crypto/sha512"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log/slog"
	"os"
	"path/filepath"
	"reflect"
	"runtime"
	"strings"
	"testing"
	"time"
)

// machine is a Host whose programs are a table: the first entry a command starts with answers.
type machine struct {
	*Host
	t       *testing.T
	ran     []string
	answers map[string]string
	fail    map[string]bool
	clock   time.Time
	pauses  []time.Duration
}

func newMachine(t *testing.T) *machine {
	m := &machine{t: t, answers: map[string]string{}, fail: map[string]bool{}, clock: time.Date(2026, 12, 23, 3, 0, 0, 0, time.UTC)}
	m.Host = &Host{root: t.TempDir(), now: func() time.Time { return m.clock }}
	m.pause = func(ctx context.Context, d time.Duration) error {
		m.pauses = append(m.pauses, d)
		m.clock = m.clock.Add(d)
		return ctx.Err()
	}
	m.run = func(_ context.Context, in io.Reader, out io.Writer, name string, args ...string) error {
		line := name + " " + strings.Join(args, " ")
		if in != nil {
			said, _ := io.ReadAll(in)
			line += " < " + string(said)
		}
		m.ran = append(m.ran, line)
		for start := range m.fail {
			if strings.HasPrefix(line, start) {
				return &Failure{Program: name, Log: []string{"it broke"}, Err: errors.New("exit status 1")}
			}
		}
		for start, answer := range m.answers {
			if strings.HasPrefix(line, start) && out != nil {
				_, _ = io.WriteString(out, answer)
			}
		}
		return nil
	}
	return m
}

func (m *machine) write(name, content string) {
	m.t.Helper()
	if err := writeFile(filepath.Join(m.root, name), []byte(content), 0o644); err != nil {
		m.t.Fatal(err)
	}
}

func (m *machine) did(start string) bool {
	for _, line := range m.ran {
		if strings.HasPrefix(line, start) {
			return true
		}
	}
	return false
}

func quiet() *slog.Logger { return slog.New(slog.NewTextHandler(io.Discard, nil)) }

// ───────────────────────── facts ─────────────────────────

func TestFactsComeFromTheSystem(t *testing.T) {
	m := newMachine(t)
	m.write("etc/os-release", "ID=ubuntu\nVERSION_ID=\"24.04\"\nPRETTY_NAME=\"Ubuntu 24.04.5 LTS\"\nVERSION_CODENAME=noble\n")
	m.write("proc/meminfo", "MemFree: 1 kB\nMemTotal:        4028172 kB\n")
	head := "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n"
	row := "   0: 00000000:%04X 00000000:0000 %s 00000000:00000000 00:00000000 00000000     0        0 %d 1\n"
	m.write("proc/net/tcp", head+fmt.Sprintf(row, 22, "0A", 100)+fmt.Sprintf(row, 80, "0A", 101)+fmt.Sprintf(row, 5555, "01", 102)+fmt.Sprintf(row, 443, "0A", 103))
	m.write("proc/77/comm", "sshd\n")
	m.write("proc/88/comm", "docker-proxy\n")
	for link, target := range map[string]string{"proc/77/fd/3": "socket:[100]", "proc/77/fd/4": "/dev/null", "proc/88/fd/3": "socket:[101]"} {
		if err := os.MkdirAll(filepath.Dir(filepath.Join(m.root, link)), 0o755); err != nil {
			t.Fatal(err)
		}
		if err := os.Symlink(target, filepath.Join(m.root, link)); err != nil {
			t.Fatal(err)
		}
	}
	m.answers["docker version"], m.answers["docker compose version"] = "29.1.0\n", "5.1.0\n"
	if err := writeJSON(m.path("proxy", "sites.json"), sites{Apps: map[string]siteEntry{"cp-1": {Site: Site{Domain: "a.example.com"}}}}); err != nil {
		t.Fatal(err)
	}
	f := m.facts(context.Background())
	if f.OS != "ubuntu" || f.OSVersion != "24.04" || f.MemoryMB != 3933 || f.Docker != "29.1.0" || f.Compose != "5.1.0" || f.DiskTotalGB == 0 {
		t.Fatalf("%+v", f)
	}
	want := []Listener{{22, "sshd"}, {80, ownProcess}, {443, ownProcess}}
	if !reflect.DeepEqual(f.Listeners, want) {
		t.Fatalf("%+v", f.Listeners)
	}
	m.fail["docker"] = true
	if f = m.facts(context.Background()); f.Docker != "" {
		t.Fatal("a Docker that does not answer is not there")
	}
}

// ───────────────────────── Docker ─────────────────────────

func TestDockerIsInstalledFromItsOwnPackages(t *testing.T) {
	for release, wanted := range map[string][]string{
		"ID=ubuntu\nVERSION_CODENAME=noble\n": {"apt-get install -y docker-ce", "curl -fsSL --proto =https"},
		"ID=\"rocky\"\nVERSION_ID=\"9.5\"\n":  {"dnf install -y docker-ce"},
	} {
		m := newMachine(t)
		m.write("etc/os-release", release)
		there := false
		plain := m.run
		m.run = func(ctx context.Context, in io.Reader, out io.Writer, name string, args ...string) error {
			if name == "systemctl" {
				there = true
			}
			if name == "docker" && !there {
				return errors.New("not found")
			}
			return plain(ctx, in, out, name, args...)
		}
		m.answers["docker version"], m.answers["docker compose version"] = "29", "5"
		said, err := m.ensureDocker(context.Background())
		if err != nil || said != "Docker 29 was installed" {
			t.Fatal(said, err)
		}
		for _, command := range append(wanted, "systemctl enable --now docker") {
			if !m.did(command) {
				t.Errorf("%q was not run: %q", command, m.ran)
			}
		}
	}
	m := newMachine(t)
	m.answers["docker version"], m.answers["docker compose version"] = "29", "5"
	if said, err := m.ensureDocker(context.Background()); err != nil || said != "Docker 29 is there" || len(m.ran) != 2 {
		t.Fatal(said, err, m.ran)
	}
	delete(m.answers, "docker compose version")
	if _, err := m.ensureDocker(context.Background()); err == nil || !strings.Contains(err.Error(), "docker-compose-plugin") {
		t.Fatal(err)
	}
	m = newMachine(t)
	m.write("etc/os-release", "ID=arch\nPRETTY_NAME=\"Arch Linux\"\n")
	if _, err := m.ensureDocker(context.Background()); err == nil || !strings.Contains(err.Error(), "Arch Linux") {
		t.Fatal(err)
	}
	m.write("etc/os-release", "ID=debian\n")
	if _, err := m.ensureDocker(context.Background()); err == nil {
		t.Fatal("no codename")
	}
	m.write("etc/os-release", "ID=debian\nVERSION_CODENAME=trixie\n")
	m.fail["apt-get"] = true
	if _, err := m.ensureDocker(context.Background()); err == nil || err.Error() != "it broke" {
		t.Fatal(err)
	}
}

func TestProgramsAreStarted(t *testing.T) {
	var out transcript
	if err := start(context.Background(), strings.NewReader("in"), &out, "sh", "-c", "cat; echo problem >&2"); err != nil {
		t.Fatal(err)
	}
	if got := out.tail(); !reflect.DeepEqual(got, []string{"inproblem"}) {
		t.Fatalf("%q", got)
	}
	err := start(context.Background(), nil, nil, "sh", "-c", "echo one; echo two >&2; exit 4")
	if err == nil || err.Error() != "two" || len(logOf(err)) != 2 || errors.Unwrap(err) == nil {
		t.Fatal(err)
	}
	if err := start(context.Background(), nil, nil, "no-such-program"); err == nil || logOf(err) != nil {
		t.Fatal(err)
	}
	long := transcript{}
	_, _ = long.Write(bytes.Repeat([]byte("0123456789\n"), 20_000))
	if len(long.end) != transcriptSize || len(long.tail()) != logLines {
		t.Fatal(len(long.end), len(long.tail()))
	}
	if got := tail("10%\r50%\r100%\n\nlast"); !reflect.DeepEqual(got, []string{"100%", "last"}) {
		t.Fatalf("%q", got)
	}
}

// ───────────────────────── what containers get ─────────────────────────

func examplePlan(t *testing.T) *Plan {
	w, id := examples(t)
	order, err := readOrder(id, w.order(), time.Unix(1767225600, 0), never)
	if err != nil {
		t.Fatal(err)
	}
	return order.Plan
}

func TestContainersGetLimitsAndNothingOfTheServer(t *testing.T) {
	p := examplePlan(t)
	values := environmentOf(p, Credentials{Database: "pw"}, map[string]string{"API_KEY": "a$b", "DB_NAME": "mine"})
	raw, err := releaseFile(p, p.Services, values)
	if err != nil {
		t.Fatal(err)
	}
	var file struct {
		Name     string
		Services map[string]map[string]any
	}
	if err := json.Unmarshal(raw, &file); err != nil {
		t.Fatal(err)
	}
	if file.Name != "cp-0b8f7f0e-9f86d081" || len(file.Services) != 3 {
		t.Fatalf("%s", raw)
	}
	for name, s := range file.Services {
		for _, forbidden := range []string{"privileged", "volumes", "ports", "cap_add", "network_mode", "pid", "devices", "user"} {
			if _, there := s[forbidden]; there {
				t.Errorf("%s has %s", name, forbidden)
			}
		}
		if s["mem_limit"] != "512m" || s["security_opt"].([]any)[0] != "no-new-privileges:true" {
			t.Errorf("%s: %v", name, s)
		}
	}
	environment := file.Services["api"]["environment"].(map[string]any)
	for name, want := range map[string]string{
		"API_KEY": "a$$b", "DB_NAME": "mine", "DATABASE_URL": "postgresql://app:pw@database:5432/app", "PORT": "8080",
		"APP_URL": "https://shop.example.com", "REDIS_URL": "redis://cache:6379/0", "LOG_LEVEL": "info",
	} {
		if environment[name] != want {
			t.Errorf("%s is %v", name, environment[name])
		}
	}
	jobs := file.Services["jobs"]
	if _, there := jobs["environment"].(map[string]any)["PORT"]; there || len(jobs["networks"].(map[string]any)) != 1 {
		t.Errorf("a worker has no address: %v", jobs)
	}
	for _, kind := range []string{"postgres", "mysql"} {
		p.Database.Engine = kind
		raw, err := dataFile(p, Credentials{Database: "pw", Root: "root"})
		if err != nil || !strings.Contains(string(raw), engines[kind].folder) || strings.Contains(string(raw), `"ports"`) {
			t.Errorf("%s: %s", err, raw)
		}
	}
}

func TestTheProxyKnowsEveryEnvironment(t *testing.T) {
	p := examplePlan(t)
	other := siteEntry{Site: Site{Port: 8081, Routes: []Route{{Path: "/", Service: "web"}}}, Release: "00000001", Ports: map[string]int{"web": 3000}}
	s := sites{Image: p.ProxyImage, Apps: map[string]siteEntry{p.App: entryOf(p), "cp-11111111": other}}
	want := `{
	admin localhost:2019
	log {
		level WARN
	}
}

# cp-0b8f7f0e
shop.example.com {
	encode zstd gzip
	header -Server
	log {
		output file /var/log/caddy/cp-0b8f7f0e.log {
			roll_size 10MiB
			roll_keep 1
		}
		format filter {
			wrap json
			fields {
				request delete
				resp_headers delete
			}
		}
	}
	route {
		@others not remote_ip 203.0.113.0/24
		respond @others "Not allowed from this address" 403
		redir /api /api/
		handle_path /api/* {
			reverse_proxy cp-0b8f7f0e-9f86d081-api:8080
		}
		handle {
			reverse_proxy cp-0b8f7f0e-9f86d081-web:8080
		}
	}
}

# cp-11111111
http://:8081 {
	encode zstd gzip
	header -Server
	log {
		output file /var/log/caddy/cp-11111111.log {
			roll_size 10MiB
			roll_keep 1
		}
		format filter {
			wrap json
			fields {
				request delete
				resp_headers delete
			}
		}
	}
	route {
		handle {
			reverse_proxy cp-11111111-00000001-web:3000
		}
	}
}
`
	if got := s.caddyfile(); got != want {
		t.Fatalf("%s", got)
	}
	if got := s.ports(); !reflect.DeepEqual(got, []int{80, 443, 8081}) {
		t.Fatal(got)
	}
}

func TestAConfigurationTheProxyRefusesIsTakenBack(t *testing.T) {
	m, ctx := newMachine(t), context.Background()
	entry := siteEntry{Site: Site{Port: 8081, Routes: []Route{{Path: "/", Service: "web"}}}, Release: "00000001", Ports: map[string]int{"web": 3000}}
	if err := m.changeSites(ctx, func(s *sites) { s.Image, s.Apps["cp-1"] = "caddy", entry }); err != nil {
		t.Fatal(err)
	}
	m.fail["docker exec cloudpilot-proxy caddy reload"] = true
	broken := entry
	broken.Release = "00000002"
	err := m.changeSites(ctx, func(s *sites) { s.Apps["cp-1"] = broken })
	if err == nil || !strings.Contains(err.Error(), "did not take") {
		t.Fatal(err)
	}
	written, _ := os.ReadFile(m.path("proxy", "conf", "Caddyfile"))
	if known, _ := m.loadSites(); known.Apps["cp-1"].Release != "00000001" || !strings.Contains(string(written), "00000001") {
		t.Fatalf("%+v\n%s", known, written)
	}
	clear(m.fail)
	if err := m.changeSites(ctx, func(s *sites) { delete(s.Apps, "cp-1") }); err != nil || !m.did("docker rm --force cloudpilot-proxy") {
		t.Fatal(err, m.ran)
	}
	m.write(folder+"/proxy/sites.json", "{")
	if err := m.changeSites(ctx, func(*sites) {}); err == nil {
		t.Fatal("a broken file is not an empty one")
	}
}

// ───────────────────────── source ─────────────────────────

func packed(t *testing.T, entries ...tar.Header) io.Reader {
	t.Helper()
	var out bytes.Buffer
	compressed := gzip.NewWriter(&out)
	writer := tar.NewWriter(compressed)
	for _, h := range entries {
		content := []byte("content")
		if h.Typeflag == tar.TypeReg {
			h.Size = int64(len(content))
		}
		if err := writer.WriteHeader(&h); err != nil {
			t.Fatal(err)
		}
		if h.Typeflag == tar.TypeReg {
			_, _ = writer.Write(content)
		}
	}
	writer.Close()
	compressed.Close()
	return &out
}

func TestTheSourceStaysInItsFolder(t *testing.T) {
	outside := t.TempDir()
	file := func(name string) tar.Header { return tar.Header{Name: name, Mode: 0o755, Typeflag: tar.TypeReg} }
	link := func(name, target string) tar.Header {
		return tar.Header{Name: name, Linkname: target, Mode: 0o777, Typeflag: tar.TypeSymlink}
	}
	into := t.TempDir()
	good := packed(t, tar.Header{Name: "a/", Mode: 0o755, Typeflag: tar.TypeDir}, file("a/run.sh"), file("b/c/d.txt"), link("a/other", "run.sh"),
		link("absolute", outside), link("a/up", "../../../etc"), tar.Header{Name: "device", Typeflag: tar.TypeChar})
	if err := unpack(good, into); err != nil {
		t.Fatal(err)
	}
	info, err := os.Stat(filepath.Join(into, "a/run.sh"))
	if err != nil || info.Mode().Perm() != 0o755 {
		t.Fatal(info, err)
	}
	if content, _ := os.ReadFile(filepath.Join(into, "a/other")); string(content) != "content" {
		t.Fatal("a link inside works")
	}
	for _, gone := range []string{"absolute", "a/up", "device"} {
		if _, err := os.Lstat(filepath.Join(into, gone)); err == nil {
			t.Errorf("%s was made", gone)
		}
	}
	for _, evil := range []io.Reader{
		packed(t, file("../evil")), packed(t, file("/evil")), packed(t, file("a/../../evil")),
		packed(t, file("a"), file("a/b")), strings.NewReader("no archive"),
	} {
		if err := unpack(evil, t.TempDir()); err == nil {
			t.Error("unpacked")
		}
	}
	// a link that is there already does not lead a later file outside
	trap := t.TempDir()
	if err := os.Symlink(outside, filepath.Join(trap, "x")); err != nil {
		t.Fatal(err)
	}
	if err := unpack(packed(t, file("x/evil")), trap); err == nil {
		t.Error("written through a link")
	}
	if left, _ := os.ReadDir(outside); len(left) != 0 {
		t.Fatal(left)
	}
}

// ───────────────────────── backups ─────────────────────────

func TestBackupsEveryDayForAsLongAsWanted(t *testing.T) {
	m, ctx := newMachine(t), context.Background()
	m.answers["docker compose -p cp-0b8f7f0e-data exec"] = "the data"
	if err := m.saveApp("cp-0b8f7f0e", AppState{Engine: "postgres", BackupDays: 7}); err != nil {
		t.Fatal(err)
	}
	if err := m.saveApp("cp-11111111", AppState{}); err != nil { // no database
		t.Fatal(err)
	}
	if _, err := m.backup(ctx, "cp-0b8f7f0e", finalMark); err != nil {
		t.Fatal(err)
	}
	for range 30 {
		m.clock = m.clock.Add(13 * time.Hour)
		if problems := m.dailyBackups(ctx); len(problems) != 0 {
			t.Fatal(problems)
		}
	}
	files, err := os.ReadDir(m.backups("cp-0b8f7f0e"))
	if err != nil || len(files) != 8 { // 7 of the days, and the last one before destroying
		t.Fatal(len(files), err)
	}
	m.clock = m.clock.Add(25 * time.Hour)
	m.fail["docker compose -p cp-0b8f7f0e-data exec"] = true
	if problems := m.dailyBackups(ctx); problems["cp-0b8f7f0e"] == nil {
		t.Fatal("a failed backup is a problem")
	}
	if again, _ := os.ReadDir(m.backups("cp-0b8f7f0e")); len(again) != len(files) {
		t.Fatal("old backups stay while there is no new one, and half a one does not count")
	}
}

func TestABackupIsPutBack(t *testing.T) {
	m, ctx := newMachine(t), context.Background()
	m.answers["docker compose"] = "the data"
	app := "cp-0b8f7f0e"
	if err := m.saveApp(app, AppState{Engine: "mysql", Title: "Demo Shop / live", Release: "9f86d081"}); err != nil {
		t.Fatal(err)
	}
	var said bytes.Buffer
	if err := m.Backup(ctx, app, &said); err != nil {
		t.Fatal(err)
	}
	file := strings.TrimSpace(said.String())
	if err := m.Restore(ctx, app, file, &said); err != nil || !strings.Contains(said.String(), "-before-restore.sql.gz") {
		t.Fatal(err, said.String())
	}
	if last := m.ran[len(m.ran)-1]; !strings.HasSuffix(last, " < the data") || !strings.Contains(last, "exec mysql ") {
		t.Fatal(last)
	}
	for _, wrong := range []struct{ app, file string }{{app, "/etc/passwd"}, {app, "/no/such.sql.gz"}, {"../etc", file}, {"cp-22222222", file}} {
		if err := m.Restore(ctx, wrong.app, wrong.file, &said); err == nil {
			t.Errorf("%+v was accepted", wrong)
		}
	}
	if err := m.Backup(ctx, "shop", &said); err == nil {
		t.Error("that is not the name of an environment")
	}
	if err := writeJSON(filepath.Join(m.root, identity), Identity{API: "https://a", ServerID: "s", Name: "vps", Key: make([]byte, 32), CloudPilot: newControl(t).public()}); err != nil {
		t.Fatal(err)
	}
	m.answers["docker ps --quiet"] = "a\nb\n"
	said.Reset()
	if err := m.Status(ctx, &said); err != nil || !strings.Contains(said.String(), "cp-0b8f7f0e  Demo Shop / live  release 9f86d081, 2 containers, database saved 2026-12-23") {
		t.Fatal(err, said.String())
	}
}

// ───────────────────────── destroying ─────────────────────────

func TestDestroyingStopsWhenTheLastBackupFails(t *testing.T) {
	m, ctx := newMachine(t), context.Background()
	app := "cp-0b8f7f0e"
	if err := m.saveApp(app, AppState{Engine: "postgres"}); err != nil {
		t.Fatal(err)
	}
	m.fail["docker compose"] = true
	m.answers["docker volume ls"] = app + "-database\n"
	var steps []StepReport
	tell := func(s StepReport) { steps = append(steps, s) }
	outcome := m.destroy(ctx, app, true, tell)
	if outcome.OK || !strings.Contains(outcome.Message, "nothing was removed") || len(outcome.Remaining) != 1 || m.did("docker volume rm") {
		t.Fatalf("%+v %q", outcome, m.ran)
	}
	clear(m.fail)
	outcome = m.destroy(ctx, app, false, tell) // the volume is still listed
	if outcome.OK || outcome.Code != "RESOURCES_REMAIN" || !m.did("docker volume rm "+app+"-database") {
		t.Fatalf("%+v %q", outcome, m.ran)
	}
	clear(m.answers)
	if outcome = m.destroy(ctx, app, false, tell); !outcome.OK || steps[len(steps)-1].Step != "VERIFY_CLEAN" {
		t.Fatalf("%+v", outcome)
	}
	m.fail["docker ps"] = true
	if outcome = m.destroy(ctx, app, false, tell); outcome.OK {
		t.Fatal("what cannot be seen is not gone")
	}
}

// ───────────────────────── the loop ─────────────────────────

func TestAnOrderIsDoneOnce(t *testing.T) {
	m, c := newMachine(t), newControl(t)
	m.now = time.Now
	a := New(m.Host, c.identity(), "1", quiet())
	c.order(map[string]any{"kind": "DESTROY", "app": "cp-0b8f7f0e"})
	again := c.queue[0]
	if _, err := a.once(context.Background()); err != nil {
		t.Fatal(err)
	}
	if outcome, _ := c.last(); !outcome.OK {
		t.Fatalf("%+v", outcome)
	}
	c.queue = append(c.queue, again)
	if _, err := a.once(context.Background()); err != nil {
		t.Fatal(err)
	}
	if len(c.outcomes) != 1 {
		t.Fatal("done twice")
	}
	if len(c.facts) != 1 {
		t.Fatalf("facts are sent when they change, not %d times", len(c.facts))
	}
	// a signed order that cannot be done is answered
	c.order(map[string]any{"kind": "DEPLOY", "plan": "{}", "plan_hash": "x"})
	if _, err := a.once(context.Background()); err != nil {
		t.Fatal(err)
	}
	if outcome, _ := c.last(); outcome.Code != "ORDER_REFUSED" || !strings.Contains(outcome.Message, "approved") {
		t.Fatalf("%+v", outcome)
	}
	m.write(folder+"/orders.json", "{")
	if !m.wasDone("anything") {
		t.Fatal("without its list the agent does nothing")
	}
}

func TestANewKeyOfCloudPilotIsKeptAndObeyed(t *testing.T) {
	m, c := newMachine(t), newControl(t)
	m.now = time.Now
	id := c.identity()
	a := New(m.Host, id, "1", quiet())
	c.change()
	c.order(map[string]any{"kind": "DESTROY", "app": "cp-0b8f7f0e"}) // signed with the new key only
	if _, err := a.once(context.Background()); err != nil {
		t.Fatal(err)
	}
	if outcome, _ := c.last(); !outcome.OK {
		t.Fatalf("%+v", outcome)
	}
	kept, err := m.Identity()
	if err != nil || kept.trusts() != id.trusts() || !bytes.Equal(kept.CloudPilot, c.public()) {
		t.Fatal(kept, err)
	}
	// somebody between here and CloudPilot offers a key of their own
	c.mu.Lock()
	c.key = newControl(t).key
	c.handover = &Handover{PublicKey: c.public(), Signature: c.sign(aboutHandover, encode(c.public()))}
	c.mu.Unlock()
	if _, err := a.once(context.Background()); err != nil {
		t.Fatal(err)
	}
	if id.trusts() != kept.trusts() {
		t.Fatal("followed a stranger")
	}
}

func TestSecretsForAnotherServerStopADeployment(t *testing.T) {
	m, c := newMachine(t), newControl(t)
	m.now = time.Now
	a := New(m.Host, c.identity(), "1", quiet())
	c.deploy(examplePlan(t)) // sealed for the server of the examples
	if _, err := a.once(context.Background()); err != nil {
		t.Fatal(err)
	}
	if outcome, _ := c.last(); outcome.Code != "SECRET_UNREADABLE" || !strings.Contains(outcome.Message, "API_KEY") {
		t.Fatalf("%+v", outcome)
	}
}

func TestTheAgentWaitsLongerWhileNobodyAnswers(t *testing.T) {
	m, c := newMachine(t), newControl(t)
	ctx, stop := context.WithCancel(context.Background())
	a := New(m.Host, c.identity(), "1", quiet())
	c.broken = 4
	plain := m.pause
	m.pause = func(inner context.Context, d time.Duration) error {
		if err := plain(inner, d); err != nil {
			return err
		}
		if len(m.pauses) == 6 {
			stop()
			return context.Canceled
		}
		return nil
	}
	if err := a.Run(ctx); err != nil {
		t.Fatal(err)
	}
	for i, least := range []time.Duration{2, 4, 8, 16, 2, 2} {
		if got := m.pauses[i]; got < least*time.Second || got > least*time.Second*5/4 {
			t.Errorf("pause %d was %s", i, got)
		}
	}
	if err := a.Run(ctx); err != nil { // told to stop
		t.Fatal(err)
	}
}

func TestTheEndOfAnOrderIsRepeated(t *testing.T) {
	m, c := newMachine(t), newControl(t)
	id := c.identity()
	a := New(m.Host, id, "1", quiet())
	c.broken = 3
	a.tellEnd(context.Background(), "1", Outcome{OK: true})
	if len(c.outcomes) != 1 || len(m.pauses) != 3 {
		t.Fatal(c.outcomes, m.pauses)
	}
	id.ServerID = "removed" // CloudPilot does not know it any more
	a.tellEnd(context.Background(), "1", Outcome{OK: true})
	if len(m.pauses) != 3 {
		t.Fatal("asked again after a no")
	}
	id.ServerID, c.broken = "s", 1000
	a.tellEnd(context.Background(), "1", Outcome{OK: true})
	if len(c.outcomes) != 1 {
		t.Fatal("after an hour it gives up")
	}
}

// ───────────────────────── joining ─────────────────────────

func TestJoiningAndLeaving(t *testing.T) {
	m, c, ctx := newMachine(t), newControl(t), context.Background()
	var said bytes.Buffer
	for _, wrong := range []struct{ api, token, why string }{
		{"http://api.example.com", "cps_good", "https://"},
		{c.url, "cpt_good", "copy the whole command"},
		{c.url, "cps_old", "used or too old"},
	} {
		if err := m.Join(ctx, wrong.api, wrong.token, "1", &said); err == nil || !strings.Contains(err.Error(), wrong.why) {
			t.Errorf("wanted %q, got %v", wrong.why, err)
		}
	}
	if _, err := m.Identity(); err != ErrNotJoined {
		t.Fatal(err)
	}
	if err := m.Join(ctx, c.url+"/", "cps_good", "1", &said); err != nil || !strings.Contains(said.String(), "Connected as vps") {
		t.Fatal(err, said.String())
	}
	id, err := m.Identity()
	if err != nil || id.ServerID != "s" || id.API != c.url {
		t.Fatal(id, err)
	}
	if _, err := NewLink(id, "1").work(ctx, nil, nil); err != nil {
		t.Fatal("the new keys are the ones CloudPilot knows:", err)
	}
	if !m.did("systemctl restart cloudpilot-agent") {
		t.Fatal(m.ran)
	}
	if err := m.saveApp("cp-0b8f7f0e", AppState{}); err != nil {
		t.Fatal(err)
	}
	said.Reset()
	if err := m.Uninstall(ctx, &said); err != nil || !strings.Contains(said.String(), "Still running: cp-0b8f7f0e") {
		t.Fatal(err, said.String())
	}
	if _, err := m.Identity(); err != ErrNotJoined {
		t.Fatal(err)
	}
	m.fail["systemctl"] = true
	if err := m.Join(ctx, c.url, "cps_good", "1", &said); err == nil || !strings.Contains(err.Error(), "service did not start") {
		t.Fatal(err)
	}
	if err := (&machine{Host: &Host{root: t.TempDir()}}).Status(ctx, &said); err != ErrNotJoined {
		t.Fatal(err)
	}
}

// ───────────────────────── the next version ─────────────────────────

func TestTheAgentIsReplacedOnlyByANewerOneOfCloudPilot(t *testing.T) {
	m, c, ctx := newMachine(t), newControl(t), context.Background()
	id := c.identity()
	if err := writeJSON(filepath.Join(m.root, identity), id); err != nil {
		t.Fatal(err)
	}
	m.write(programFile, "old")
	content := func() string {
		raw, err := os.ReadFile(filepath.Join(m.root, programFile))
		if err != nil {
			t.Fatal(err)
		}
		return string(raw)
	}

	var packed, said bytes.Buffer
	zipped := gzip.NewWriter(&packed)
	files := tar.NewWriter(zipped)
	_ = files.WriteHeader(&tar.Header{Name: "cloudpilot-agent", Typeflag: tar.TypeReg, Size: 3})
	_, _ = files.Write([]byte("new"))
	_ = errors.Join(files.Close(), zipped.Close())
	archive := "cloudpilot-agent_linux_" + runtime.GOARCH + ".tar.gz"
	sum := sha256.Sum256(packed.Bytes())
	list := "# CloudPilot programs 0.2.0\n" + hex.EncodeToString(sum[:]) + "  " + archive + "\n"
	whole := sha512.Sum384([]byte(list))
	mark, err := ecdsa.SignASN1(rand.Reader, c.key, whole[:])
	if err != nil {
		t.Fatal(err)
	}
	c.program = published{Version: "0.2.0", Folder: c.url + "/release"}
	c.files = map[string][]byte{"/release/checksums.txt": []byte(list), "/release/checksums.txt.sig": mark, "/release/" + archive: packed.Bytes()}

	stranger := encode(newControl(t).public())
	if err := m.Update(ctx, stranger, "0.1.0", &said); err == nil || !strings.Contains(err.Error(), "nothing was changed") || content() != "old" {
		t.Fatal(err)
	}
	key := encode(c.public())
	for _, now := range []string{"0.2.0", "0.10.0"} {
		if err := m.Update(ctx, key, now, &said); err != nil || content() != "old" || !strings.Contains(said.String(), now+" is the newest") {
			t.Fatal(err, said.String())
		}
	}
	if err := m.Update(ctx, key, "0.1.0", &said); err != nil || content() != "new" || !m.did("systemctl restart cloudpilot-agent") {
		t.Fatal(err, content())
	}
	info, err := os.Stat(filepath.Join(m.root, programFile))
	if err != nil || info.Mode().Perm() != 0o755 {
		t.Fatal(info, err)
	}
	m.fail["systemctl restart"] = true
	if err := m.Update(ctx, key, "0.1.0", &said); err == nil || !strings.Contains(err.Error(), "did not start") {
		t.Fatal(err)
	}
}
