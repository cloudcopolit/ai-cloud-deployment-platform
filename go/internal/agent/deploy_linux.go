package agent

import (
	"archive/tar"
	"compress/gzip"
	"context"
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"net/http"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"time"

	"github.com/cloudcopolit/ai-cloud-deployment-platform/go/internal/bridge"
	"github.com/cloudcopolit/ai-cloud-deployment-platform/go/internal/web"
)

const (
	keepReleases  = 3 // images and files of the newest ones, to go back quickly
	healthyWithin = 5 * time.Minute
	readyWithin   = 3 * time.Minute
	mostSource    = 4 << 30 // bytes after unpacking
	mostFiles     = 200_000
	crashes       = 3 // so many restarts mean that it will not start
)

// problem ends an order with a code the page can explain.
type problem struct {
	code string
	step string
	err  error
}

func (p *problem) Error() string { return p.err.Error() }
func (p *problem) Unwrap() error { return p.err }

// AppState is what the agent remembers about an environment.
type AppState struct {
	Title      string      `json:"title"`
	Release    string      `json:"release"`
	Engine     string      `json:"engine"`
	BackupDays int         `json:"backup_days"`
	LastBackup time.Time   `json:"last_backup"`
	Secret     Credentials `json:"secret"`
	// how many copies of each service the agent may run by itself
	Scale map[string]Scale `json:"scale,omitempty"`
	// newest first; what older releases left is removed
	Releases []PastRelease `json:"releases"`
}

type PastRelease struct {
	Release string   `json:"release"`
	Images  []string `json:"images"`
}

func (h *Host) appFile(app string, parts ...string) string {
	return h.path(append([]string{"apps", app}, parts...)...)
}

func (h *Host) loadApp(app string) (AppState, error) {
	var state AppState
	err := readJSON(h.appFile(app, "app.json"), &state)
	if errors.Is(err, fs.ErrNotExist) {
		err = nil
	}
	return state, err
}

func (h *Host) saveApp(app string, state AppState) error {
	return writeJSON(h.appFile(app, "app.json"), state)
}

func password() (string, error) {
	raw := make([]byte, 24)
	_, err := rand.Read(raw)
	return hex.EncodeToString(raw), err // letters and digits: it goes into an address
}

// deployment is one order on its way.
type deployment struct {
	*Host
	plan    *Plan
	secrets map[string]string
	tell    func(StepReport)
	fetch   func(context.Context) (io.ReadCloser, error)
	state   AppState
	id      *Identity
	// a new release begins with as many copies as the busy one before it has
	start map[string]int
	// what a healthy copy of a service answers with
	healthy map[string]string
}

// step runs one part and tells the page how it went.
func (d *deployment) step(name, code string, part func() (string, []string, error)) error {
	d.tell(StepReport{Step: name, Status: "RUNNING"})
	message, log, err := part()
	if err != nil {
		if len(log) == 0 {
			log = logOf(err)
		}
		d.tell(StepReport{Step: name, Status: "FAILED", Message: err.Error(), Log: log})
		return &problem{code: code, step: name, err: err}
	}
	d.tell(StepReport{Step: name, Status: "SUCCESS", Message: message, Log: log})
	return nil
}

// deploy brings a release next to the one that runs, waits until it is healthy, moves the
// visitors over and only then stops the old one. Whatever fails before that changes nothing for
// visitors.
func (d *deployment) deploy(ctx context.Context) ([]Thing, error) {
	things, err := d.bringUp(ctx)
	if err != nil && d.plan.Fleet != nil && d.plan.isMain(d.id.ServerID) {
		d.release(bridge.Gone) // the others wait for a word, however early it ended here
	}
	return things, err
}

func (d *deployment) bringUp(ctx context.Context) ([]Thing, error) {
	var err error
	if d.state, err = d.loadApp(d.plan.App); err != nil {
		return nil, err
	}
	d.learnCopies(ctx)
	if !d.plan.isMain(d.id.ServerID) {
		return d.join(ctx)
	}
	if err := d.step("APPLY", "PREPARE_FAILED", func() (string, []string, error) { return d.prepare(ctx) }); err != nil {
		return nil, err
	}
	if err := d.step("BUILD", "BUILD_FAILED", func() (string, []string, error) { return d.build(ctx) }); err != nil {
		return nil, err
	}
	file, err := d.writeRelease()
	if err != nil {
		return nil, err
	}
	if err := d.releaseCommands(ctx, file); err != nil {
		return nil, d.takeBack(ctx, file, err)
	}
	for _, part := range d.lastParts(file) {
		if err := d.step(part.name, part.code, func() (string, []string, error) { return part.do(ctx) }); err != nil {
			return nil, d.takeBack(ctx, file, err)
		}
	}
	if err := d.settle(ctx); err != nil {
		return nil, err
	}
	if d.plan.Fleet != nil {
		d.release(bridge.Done)
	} else {
		d.closeBridge(ctx)
	}
	return d.things(ctx), nil
}

type part struct {
	name, code string
	do         func(context.Context) (string, []string, error)
}

// lastParts bring the release up and the visitors to it. With other servers, nobody is led
// anywhere before each of them says that the release works there too.
func (d *deployment) lastParts(file string) []part {
	begin := func(ctx context.Context) (string, []string, error) { return "", nil, d.begin(ctx, file) }
	check := part{"HEALTH_CHECK", "HEALTH_CHECK_FAILED", d.checkSite}
	if d.plan.Fleet == nil {
		return []part{{"ROLLOUT", "RELEASE_NOT_HEALTHY", func(ctx context.Context) (string, []string, error) {
			err := d.begin(ctx, file)
			if err == nil {
				err = d.switchOver(ctx, file)
			}
			return "", logOf(err), err
		}}, check}
	}
	check.do = func(ctx context.Context) (string, []string, error) {
		if err := d.switchOver(ctx, file); err != nil {
			return "", logOf(err), err
		}
		return d.checkSite(ctx)
	}
	return []part{
		{"ROLLOUT", "RELEASE_NOT_HEALTHY", begin},
		{"SERVERS", "OTHER_SERVER_FAILED", d.waitForOthers},
		check,
	}
}

// settle remembers that this release runs, and forgets what is too old to go back to.
func (d *deployment) settle(ctx context.Context) error {
	d.state.Release = d.plan.Release
	d.state.Scale = scaleOf(d.plan, d.id.ServerID)
	if err := d.saveApp(d.plan.App, d.state); err != nil {
		return err
	}
	d.tidy(ctx)
	return nil
}

// prepare installs what the server needs and starts the data stores.
func (d *deployment) prepare(ctx context.Context) (string, []string, error) {
	said, err := d.ensureDocker(ctx)
	if err != nil {
		return "", nil, err
	}
	if err := d.ensureNetworks(ctx); err != nil {
		return "", nil, err
	}
	if err := d.ensureShared(ctx); err != nil {
		return "", nil, err
	}
	if d.state.Secret.Database == "" {
		if d.state.Secret.Database, err = password(); err != nil {
			return "", nil, err
		}
		if d.state.Secret.Root, err = password(); err != nil {
			return "", nil, err
		}
	}
	hadDatabase := d.state.Engine != ""
	d.state.Title, d.state.BackupDays, d.state.Engine = d.plan.Title, 0, ""
	if d.plan.Database != nil {
		d.state.Engine, d.state.BackupDays = d.plan.Database.Engine, d.plan.Database.BackupDays
	}
	// before anything starts: the password has to outlive a crash
	if err := d.saveApp(d.plan.App, d.state); err != nil {
		return "", nil, err
	}
	if err := d.startData(ctx); err != nil {
		return "", nil, err
	}
	if err := d.openBridge(ctx); err != nil {
		return "", logOf(err), err
	}
	if hadDatabase && d.state.Engine != "" {
		file, err := d.backup(ctx, d.plan.App, "before-"+d.plan.Release)
		if err != nil {
			return "", nil, fmt.Errorf("no backup, so nothing was changed: %w", err)
		}
		said += "; the database was saved to " + file
	}
	return said, nil, nil
}

func (d *deployment) ensureNetworks(ctx context.Context) error {
	for _, network := range []string{proxyNetwork, d.plan.App} {
		if err := d.ensureNetwork(ctx, network); err != nil {
			return err
		}
	}
	return nil
}

func (h *Host) ensureNetwork(ctx context.Context, name string) error {
	if _, err := h.docker(ctx, "network", "inspect", "--format", "{{.Name}}", name); err == nil {
		return nil
	}
	_, err := h.docker(ctx, "network", "create", "--label", labelApp+"="+name, name)
	return err
}

func (d *deployment) startData(ctx context.Context) error {
	file := d.appFile(d.plan.App, "data.json")
	if d.plan.Database == nil && d.plan.Cache == nil {
		if _, err := os.Stat(file); err != nil {
			return nil // there never was any
		}
	}
	content, err := dataFile(d.plan, d.state.Secret)
	if err != nil {
		return err
	}
	if err := writeFile(file, content, 0o600); err != nil {
		return err
	}
	// a data store the design dropped stops; its volume stays until the environment is destroyed
	if _, err := d.docker(ctx, "compose", "-f", file, "up", "--detach", "--remove-orphans", "--quiet-pull"); err != nil {
		return err
	}
	if d.plan.Database == nil {
		return nil
	}
	return d.waitForDatabase(ctx, d.plan.App, d.plan.Database.Engine)
}

func (h *Host) waitForDatabase(ctx context.Context, app, kind string) error {
	deadline := h.now().Add(readyWithin)
	for {
		err := h.inDatabase(ctx, app, nil, io.Discard, engines[kind].ready)
		if err == nil {
			return nil
		}
		if h.now().After(deadline) {
			log, _ := h.docker(ctx, "compose", "-p", dataProject(app), "logs", "--no-log-prefix", "--tail", "40", "database")
			return &Failure{Program: "The database did not start", Log: tail(log), Err: err}
		}
		if err := h.pause(ctx, 2*time.Second); err != nil {
			return err
		}
	}
}

func (h *Host) inDatabase(ctx context.Context, app string, in io.Reader, out io.Writer, command []string) error {
	args := append([]string{"compose", "-p", dataProject(app), "exec", "--no-TTY", "database"}, command...)
	return h.run(ctx, in, out, "docker", args...)
}

// ───────────────────────── images ─────────────────────────

func (d *deployment) build(ctx context.Context) (string, []string, error) {
	var missing []Build
	for _, b := range d.plan.Builds {
		if _, err := d.docker(ctx, "image", "inspect", "--format", "{{.Id}}", b.Image); err != nil {
			missing = append(missing, b)
		}
	}
	if len(missing) == 0 {
		return "Every image is here already", nil, nil
	}
	if d.plan.Source == nil {
		return "", nil, errors.New("an image is missing and the plan has no source to build it from")
	}
	folder, err := os.MkdirTemp(d.path(), "build-")
	if err != nil {
		return "", nil, err
	}
	defer os.RemoveAll(folder)
	if err := d.unpackSource(ctx, folder); err != nil {
		return "", nil, err
	}
	var log []string
	for _, b := range missing {
		var said transcript
		if err := d.buildOne(ctx, folder, b, &said); err != nil {
			return "", logOf(err), fmt.Errorf("the image %s could not be built: %w", b.Image, err)
		}
		log = append(log, said.tail()...)
	}
	return fmt.Sprintf("Built %d of %d images", len(missing), len(d.plan.Builds)), log[max(0, len(log)-logLines):], nil
}

// unpackSource downloads the archive of the plan, compares it with the plan, and only then
// unpacks it.
func (d *deployment) unpackSource(ctx context.Context, into string) error {
	body, err := d.fetch(ctx)
	if err != nil {
		return fmt.Errorf("the source could not be fetched: %w", err)
	}
	defer body.Close()
	archive, err := os.CreateTemp(d.path(), "source-")
	if err != nil {
		return err
	}
	defer os.Remove(archive.Name())
	defer archive.Close()
	sum := sha256.New()
	if _, err := io.Copy(io.MultiWriter(archive, sum), io.LimitReader(body, d.plan.Source.Size+1)); err != nil {
		return fmt.Errorf("the source did not arrive completely: %w", err)
	}
	if hex.EncodeToString(sum.Sum(nil)) != d.plan.Source.SHA256 {
		return errors.New("the source is not the one that was approved")
	}
	if _, err := archive.Seek(0, io.SeekStart); err != nil {
		return err
	}
	return unpack(archive, into)
}

// unpack writes files, folders and links below one folder. os.Root makes sure that nothing,
// not even through a link, lands outside of it.
func unpack(archive io.Reader, into string) error {
	compressed, err := gzip.NewReader(archive)
	if err != nil {
		return err
	}
	root, err := os.OpenRoot(into)
	if err != nil {
		return err
	}
	defer root.Close()
	var bytes int64
	reader := tar.NewReader(compressed)
	for count := 0; ; count++ {
		header, err := reader.Next()
		if errors.Is(err, io.EOF) {
			return nil
		}
		if err != nil {
			return err
		}
		if bytes += header.Size; bytes > mostSource || count > mostFiles {
			return errors.New("the source is too large")
		}
		if err := unpackOne(root, into, header, reader); err != nil {
			return fmt.Errorf("%s: %w", header.Name, err)
		}
	}
}

func unpackOne(root *os.Root, folder string, header *tar.Header, content io.Reader) error {
	name := filepath.FromSlash(strings.TrimSuffix(header.Name, "/"))
	if !filepath.IsLocal(name) {
		return errors.New("it would leave the folder")
	}
	if err := makeFolders(root, filepath.Dir(name)); err != nil {
		return err
	}
	switch header.Typeflag {
	case tar.TypeDir:
		return makeFolders(root, name)
	case tar.TypeReg:
		mode := fs.FileMode(0o644)
		if header.Mode&0o100 != 0 {
			mode = 0o755
		}
		file, err := root.OpenFile(name, os.O_CREATE|os.O_WRONLY|os.O_TRUNC, mode)
		if err != nil {
			return err
		}
		_, err = io.Copy(file, content)
		return errors.Join(err, file.Close())
	case tar.TypeSymlink:
		target := filepath.Join(filepath.Dir(name), filepath.FromSlash(header.Linkname))
		if filepath.IsAbs(header.Linkname) || !filepath.IsLocal(target) {
			return nil // useless in a build
		}
		// the folder it goes into was opened through root above, so it is inside
		return os.Symlink(header.Linkname, filepath.Join(folder, name))
	default:
		return nil
	}
}

func makeFolders(root *os.Root, name string) error {
	if name == "." {
		return nil
	}
	if err := makeFolders(root, filepath.Dir(name)); err != nil {
		return err
	}
	if err := root.Mkdir(name, 0o755); err != nil && !errors.Is(err, fs.ErrExist) {
		return err
	}
	folder, err := root.Open(name) // refuses a link that leads outside
	if err != nil {
		return err
	}
	defer folder.Close()
	if info, err := folder.Stat(); err != nil || !info.IsDir() {
		return errors.New("a folder of its path is not a folder")
	}
	return nil
}

// ───────────────────────── release ─────────────────────────

func (d *deployment) writeRelease() (string, error) {
	return d.writeServices(d.plan.Services, environmentOf(d.plan, d.state.Secret, d.secrets))
}

func (d *deployment) writeServices(here []Service, environment map[string]string) (string, error) {
	started := slices.Clone(here)
	for i, s := range started {
		started[i].Copies = d.copiesOf(s)
	}
	content, err := releaseFile(d.plan, started, environment)
	if err != nil {
		return "", err
	}
	file := d.appFile(d.plan.App, "releases", d.plan.Release, "compose.json")
	return file, writeFile(file, content, 0o600)
}

// copiesOf is with how many a service starts.
func (d *deployment) copiesOf(s Service) int { return max(s.Copies, min(d.start[s.Name], s.Most)) }

func (d *deployment) siteFile(release string) string {
	return d.appFile(d.plan.App, "releases", release, "site.json")
}

func (d *deployment) releaseCommands(ctx context.Context, file string) error {
	if len(d.plan.ReleaseCommands) == 0 {
		d.tell(StepReport{Step: "RELEASE", Status: "SKIPPED"})
		return nil
	}
	return d.step("RELEASE", "RELEASE_COMMAND_FAILED", func() (string, []string, error) {
		var said transcript
		for _, c := range d.plan.ReleaseCommands {
			err := d.run(ctx, nil, &said, "docker", "compose", "-f", file, "run", "--rm", "--no-deps", "--no-TTY", c.Service, "sh", "-c", c.Command)
			if err != nil {
				return "", append(said.tail(), logOf(err)...), fmt.Errorf("%s: %w", c.Command, err)
			}
		}
		return "", said.tail(), nil
	})
}

func upCommand(file string) []string {
	return []string{"compose", "-f", file, "up", "--detach", "--no-build", "--no-deps"}
}

// begin starts what answers visitors next to the release before, and waits until it is healthy.
func (d *deployment) begin(ctx context.Context, file string) error {
	var fronts []string
	for _, s := range d.plan.fronts() {
		fronts = append(fronts, s.Name)
	}
	if len(fronts) == 0 {
		return nil
	}
	if _, err := d.docker(ctx, append(upCommand(file), fronts...)...); err != nil {
		return err
	}
	for _, s := range d.plan.fronts() {
		if err := d.waitHealthy(ctx, s); err != nil {
			return err
		}
	}
	return nil
}

// switchOver leads the visitors to the new release, stops the old one, and starts the workers.
func (d *deployment) switchOver(ctx context.Context, file string) error {
	entry := entryOf(d.plan)
	if d.plan.Fleet != nil {
		entry.Others, entry.Health = d.entrances(), map[string]question{}
		for _, s := range d.plan.fronts() {
			entry.Health[s.Name] = question{Path: s.HealthPath, Status: d.healthy[s.Name]}
		}
		if err := d.serve(ctx, d.plan.Release); err != nil {
			return err
		}
	}
	if err := writeJSON(d.siteFile(d.plan.Release), entry); err != nil {
		return err
	}
	if len(d.plan.Site.Routes) > 0 {
		err := d.changeSites(ctx, func(s *sites) { s.Image, s.Apps[d.plan.App] = d.plan.ProxyImage, entry })
		if err != nil {
			return err
		}
	}
	// a worker runs in one release at a time, or the same job is done twice
	if err := d.stopOthers(ctx); err != nil {
		return err
	}
	if _, err := d.docker(ctx, upCommand(file)...); err != nil {
		return err
	}
	for _, s := range d.plan.Services {
		if s.Port == 0 {
			if err := d.waitRunning(ctx, s); err != nil {
				return err
			}
		}
	}
	if len(d.plan.Site.Routes) == 0 { // it had an address before
		return d.changeSites(ctx, func(s *sites) { delete(s.Apps, d.plan.App) })
	}
	return nil
}

type container struct {
	ID    string
	State struct {
		Status   string
		ExitCode int
	}
	RestartCount    int
	NetworkSettings struct {
		Networks map[string]struct{ IPAddress string }
	}
}

func (d *deployment) containersOf(ctx context.Context, service string) ([]container, error) {
	ids, err := d.lines(ctx, "ps", "--all", "--quiet", "--no-trunc",
		"--filter", "label="+labelApp+"="+d.plan.App,
		"--filter", "label="+labelRelease+"="+d.plan.Release,
		"--filter", "label="+labelService+"="+service)
	if err != nil || len(ids) == 0 {
		return nil, err
	}
	text, err := d.docker(ctx, append([]string{"inspect"}, ids...)...)
	if err != nil {
		return nil, err
	}
	var found []container
	return found, json.Unmarshal([]byte(text), &found)
}

// crashed is the reason to stop waiting, with what the container said last.
func (d *deployment) crashed(ctx context.Context, name string, c container) error {
	switch {
	case c.State.Status == "exited", c.State.Status == "dead", c.State.Status == "restarting" && c.RestartCount >= crashes:
		return d.whatItSaid(ctx, c, fmt.Errorf("%s stopped with exit code %d", name, c.State.ExitCode))
	case c.RestartCount >= 2*crashes: // up again just now, when Docker no longer knows the exit code
		return d.whatItSaid(ctx, c, fmt.Errorf("%s keeps stopping: it was started %d times", name, c.RestartCount+1))
	}
	return nil
}

func (d *deployment) whatItSaid(ctx context.Context, c container, reason error) error {
	var said transcript
	_ = d.run(ctx, nil, &said, "docker", "logs", "--tail", "60", c.ID)
	return &unhealthy{reason: reason, log: said.tail()}
}

type unhealthy struct {
	reason error
	log    []string
}

func (u *unhealthy) Error() string { return u.reason.Error() }
func (u *unhealthy) Unwrap() error { return &Failure{Log: u.log, Err: u.reason} }

// waitHealthy asks every copy itself, not through the proxy: visitors do not see it yet.
func (d *deployment) waitHealthy(ctx context.Context, s Service) error {
	visitor := web.Client(5 * time.Second)
	deadline := d.now().Add(healthyWithin)
	last := errors.New("it did not answer")
	for {
		copies, err := d.containersOf(ctx, s.Name)
		if err != nil {
			return err
		}
		healthy := 0
		for _, c := range copies {
			if err := d.crashed(ctx, s.Name, c); err != nil {
				return err
			}
			address := fmt.Sprintf("http://%s:%d%s", c.NetworkSettings.Networks[d.plan.App].IPAddress, s.Port, s.HealthPath)
			var status int
			if status, last = asks(ctx, visitor, address, d.host()); last == nil {
				healthy++
				d.healthy[s.Name] = fmt.Sprintf("%dxx", status/100)
			}
		}
		if healthy == d.copiesOf(s) {
			return nil
		}
		if d.now().After(deadline) && len(copies) > 0 {
			return d.whatItSaid(ctx, copies[0], fmt.Errorf("%s is not healthy at %s: %w", s.Name, s.HealthPath, last))
		}
		if err := d.pause(ctx, 2*time.Second); err != nil {
			return err
		}
	}
}

// host is the name visitors use: some applications answer to nothing else.
func (d *deployment) host() string { return hostIn(d.plan.Site.URL) }

func answers(ctx context.Context, visitor *http.Client, address, host string) error {
	_, err := asks(ctx, visitor, address, host)
	return err
}

func asks(ctx context.Context, visitor *http.Client, address, host string) (int, error) {
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, address, nil)
	if err != nil {
		return 0, err
	}
	req.Host = host
	res, err := visitor.Do(req)
	if err != nil {
		return 0, errors.New("no answer")
	}
	res.Body.Close()
	if res.StatusCode >= 400 {
		return res.StatusCode, fmt.Errorf("it answers with HTTP %d", res.StatusCode)
	}
	return res.StatusCode, nil
}

// waitRunning gives a worker ten seconds to fail: it has no address to ask.
func (d *deployment) waitRunning(ctx context.Context, s Service) error {
	for range 5 {
		if err := d.pause(ctx, 2*time.Second); err != nil {
			return err
		}
		copies, err := d.containersOf(ctx, s.Name)
		if err != nil {
			return err
		}
		if len(copies) == 0 {
			return fmt.Errorf("%s was not started", s.Name)
		}
		for _, c := range copies {
			if err := d.crashed(ctx, s.Name, c); err != nil {
				return err
			}
		}
	}
	return nil
}

// stopOthers removes the containers of every other release of this environment.
func (d *deployment) stopOthers(ctx context.Context) error {
	return d.removeContainers(ctx, func(release string) bool { return release != "" && release != d.plan.Release })
}

func (d *deployment) removeContainers(ctx context.Context, which func(release string) bool) error {
	out, err := d.docker(ctx, "ps", "--all", "--no-trunc", "--filter", "label="+labelApp+"="+d.plan.App,
		"--format", `{{.ID}} {{.Label "`+labelRelease+`"}}`)
	if err != nil {
		return err
	}
	var ids []string
	for _, line := range strings.Split(out, "\n") {
		if id, release, ok := strings.Cut(line, " "); ok && which(release) {
			ids = append(ids, id)
		}
	}
	if len(ids) == 0 {
		return nil
	}
	if _, err := d.docker(ctx, append([]string{"stop", "--timeout", "30"}, ids...)...); err != nil {
		return err
	}
	_, err = d.docker(ctx, append([]string{"rm", "--force", "--volumes"}, ids...)...)
	return err
}

// takeBack undoes a release that did not work out. The visitors stay with, or return to, the
// release before, and its workers start again.
func (d *deployment) takeBack(ctx context.Context, file string, cause error) error {
	ctx, stop := context.WithTimeout(context.WithoutCancel(ctx), 5*time.Minute)
	defer stop()
	before := d.state.Release
	if before == d.plan.Release {
		return cause // the same release again: there is nothing else to go back to
	}
	if before != "" {
		old := d.appFile(d.plan.App, "releases", before, "compose.json")
		if _, err := d.docker(ctx, "compose", "-f", old, "up", "--detach", "--no-build", "--no-deps"); err != nil {
			return errors.Join(cause, fmt.Errorf("the release before could not be started again: %w", err))
		}
	}
	if err := errors.Join(d.serveAgain(before), d.sitesBack(ctx, before)); err != nil {
		return errors.Join(cause, err)
	}
	if err := d.removeContainers(ctx, func(release string) bool { return release == d.plan.Release }); err != nil {
		return errors.Join(cause, err)
	}
	_ = os.RemoveAll(filepath.Dir(file))
	return cause
}

// sitesBack leads visitors to the release before, if they were moved already.
func (d *deployment) sitesBack(ctx context.Context, before string) error {
	known, err := d.loadSites()
	if err != nil || known.Apps[d.plan.App].Release != d.plan.Release {
		return err
	}
	old := siteEntry{}
	if before != "" {
		if err := readJSON(d.siteFile(before), &old); err != nil {
			return err
		}
	}
	return d.changeSites(ctx, func(s *sites) {
		if len(old.Site.Routes) == 0 {
			delete(s.Apps, d.plan.App)
		} else {
			s.Apps[d.plan.App] = old
		}
	})
}

// checkSite asks through the proxy, like a visitor. From here the visitor is this server, so
// "not from this address" is a good answer when there is a list of addresses, and so is the
// way to https when there is a domain.
func (d *deployment) checkSite(ctx context.Context) (string, []string, error) {
	site := d.plan.Site
	if len(site.Routes) == 0 {
		return "Nothing of it is open to the network", nil, nil
	}
	port := site.Port
	if site.Domain != "" {
		port = 80
	}
	main := site.Routes[len(site.Routes)-1]
	path := main.Path
	for _, s := range d.plan.Services {
		if s.Name == main.Service && !main.Strip {
			path = s.HealthPath
		}
	}
	address := fmt.Sprintf("http://127.0.0.1:%d%s", port, path)
	var last error
	for range 15 {
		if last = answers(ctx, web.Client(5*time.Second), address, d.host()); last == nil {
			return "The proxy leads to this release", nil, nil
		}
		if len(site.Allowed) > 0 && strings.HasSuffix(last.Error(), "HTTP 403") {
			return "The proxy leads to this release, for the addresses on the list", nil, nil
		}
		if err := d.pause(ctx, time.Second); err != nil {
			return "", nil, err
		}
	}
	return "", nil, fmt.Errorf("the proxy does not lead to the release: %w", last)
}

// tidy removes what older releases left. Nothing here can make a deployment fail.
func (d *deployment) tidy(ctx context.Context) {
	var images []string
	for _, s := range d.plan.Services {
		images = append(images, s.Image)
	}
	images = unique(images)
	past := []PastRelease{{Release: d.plan.Release, Images: images}}
	for _, r := range d.state.Releases {
		if r.Release != d.plan.Release {
			past = append(past, r)
		}
	}
	kept := map[string]bool{}
	for i, r := range past {
		for _, image := range r.Images {
			if i < keepReleases {
				kept[image] = true
			}
		}
	}
	for _, r := range past[min(len(past), keepReleases):] {
		for _, image := range r.Images {
			if !kept[image] {
				_, _ = d.docker(ctx, "image", "rm", image)
			}
		}
		_ = os.RemoveAll(d.appFile(d.plan.App, "releases", r.Release))
	}
	d.state.Releases = past[:min(len(past), keepReleases)]
	_ = d.saveApp(d.plan.App, d.state)
	_, _ = d.docker(ctx, "builder", "prune", "--force", "--filter", "until=336h")
}

func (d *deployment) things(ctx context.Context) []Thing {
	found := []Thing{}
	out, err := d.docker(ctx, "ps", "--filter", "label="+labelApp+"="+d.plan.App, "--format", "{{.ID}} {{.Names}}")
	if err == nil {
		for _, line := range strings.Split(out, "\n") {
			if id, name, ok := strings.Cut(line, " "); ok {
				found = append(found, Thing{Type: "container", Name: name, ID: id})
			}
		}
	}
	if d.plan.Database != nil {
		found = append(found, Thing{Type: "volume", Name: databaseVolume(d.plan.App)})
	}
	return found[:min(len(found), 100)]
}
