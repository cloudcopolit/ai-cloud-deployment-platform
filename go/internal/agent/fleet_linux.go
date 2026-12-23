package agent

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
	"net"
	"os"
	"path/filepath"
	"slices"
	"strconv"
	"time"

	"github.com/cloudcopolit/ai-cloud-deployment-platform/go/internal/bridge"
	"github.com/cloudcopolit/ai-cloud-deployment-platform/go/internal/web"
)

// An environment on several servers. The main server builds, migrates and starts the release, and
// then offers it to the others: the images, and the values the application gets there, with the
// password of the database that only the servers know. The others start it next to the release
// they have and say whether it works. Only when all of them said yes do visitors move, everywhere
// at once; otherwise everybody keeps what they had.

const (
	noContactFor   = 10 * time.Minute // another server gives up on a main one that never answered
	mainTakes      = time.Hour        // at most, until it offers the release: it may build for long
	othersTake     = 30 * time.Minute // at most, to fetch the images and start
	verdictIn      = 40 * time.Minute
	lookForNews    = 3 * time.Second
	waitForVisitor = time.Minute
)

func bridgeName(app string) string { return app + "-bridge" }

func (h *Host) bridge(app string) bridge.Folder { return bridge.Folder(h.appFile(app, "bridge")) }

// program is what a container of this server can run as the bridge: the file of this agent.
func (h *Host) program() program {
	file := filepath.Join(h.root, programFile)
	raw, _ := os.ReadFile(file)
	sum := sha256.Sum256(raw)
	return program{path: file, sum: hex.EncodeToString(sum[:8])}
}

func hostPort(address string, port int) string { return net.JoinHostPort(address, strconv.Itoa(port)) }

func peer(s FleetServer) bridge.Peer { return bridge.Peer{ID: s.ID, Name: s.Name, Key: s.Key} }

// openBridge connects the main server with the others, or this one with the main one. What
// visitors use now stays as it is.
func (d *deployment) openBridge(ctx context.Context) error {
	if d.plan.Fleet == nil {
		return nil
	}
	app, folder := d.plan.App, d.bridge(d.plan.App)
	if err := folder.EnsureKeys(d.id.signer(), d.id.ServerID, app); err != nil {
		return err
	}
	before, err := folder.Configured()
	if err != nil && !isMissing(err) {
		return err
	}
	config := bridge.Config{App: app}
	if d.plan.isMain(d.id.ServerID) {
		config.Serving, config.Stores = d.state.Release, map[string]string{}
		if d.plan.Database != nil {
			config.Stores["database"] = "database:" + strconv.Itoa(engines[d.plan.Database.Engine].port)
		}
		if d.plan.Cache != nil {
			config.Stores["cache"] = "cache:6379"
		}
		for _, s := range d.plan.Fleet.Others {
			config.Peers = append(config.Peers, peer(s))
		}
		config.Entrances = entrancesFor(d.plan, before.Entrances)
		if err := os.RemoveAll(filepath.Dir(folder.Word(d.plan.Release, "x"))); err != nil {
			return err
		}
	} else {
		main := peer(d.plan.Fleet.Main)
		config.Main, config.Copies, config.Listen = &main, before.Copies, map[string]string{}
		config.Address = hostPort(d.plan.Fleet.Main.Address, d.plan.Fleet.Port)
		if d.plan.Database != nil {
			config.Listen["database"] = ":" + strconv.Itoa(engines[d.plan.Database.Engine].port)
		}
		if d.plan.Cache != nil {
			config.Listen["cache"] = ":6379"
		}
	}
	if err := folder.Configure(config); err != nil {
		return err
	}
	content, err := bridgeFile(d.plan, d.program(), string(folder), config)
	if err != nil {
		return err
	}
	file := d.appFile(app, "bridge.json")
	if err := writeFile(file, content, 0o600); err != nil {
		return err
	}
	_, err = d.docker(ctx, "compose", "-f", file, "up", "--detach")
	return err
}

// entrancesFor keeps the ports that are in use, because the proxy still leads visitors there, and
// adds one for each new pair of a service and a server.
func entrancesFor(p *Plan, before []bridge.Entrance) []bridge.Entrance {
	known, taken := []bridge.Entrance{}, map[int]bool{}
	for _, e := range before {
		if slices.ContainsFunc(p.Fleet.Others, func(s FleetServer) bool { return s.ID == e.Peer }) {
			known, taken[e.Port] = append(known, e), true
		}
	}
	free := bridge.FirstEntrance
	for _, other := range p.Fleet.Others {
		for _, s := range p.fronts() {
			if slices.ContainsFunc(known, func(e bridge.Entrance) bool { return e.Peer == other.ID && e.Service == s.Name }) {
				continue
			}
			for taken[free] {
				free++
			}
			known, taken[free] = append(known, bridge.Entrance{Port: free, Peer: other.ID, Service: s.Name}), true
		}
	}
	return known
}

// entrances are where the proxy finds the copies on the other servers, by service.
func (d *deployment) entrances() map[string][]string {
	config, err := d.bridge(d.plan.App).Configured()
	if err != nil {
		return nil
	}
	found := map[string][]string{}
	for _, e := range config.Entrances {
		if slices.ContainsFunc(d.plan.fronts(), func(s Service) bool { return s.Name == e.Service }) {
			found[e.Service] = append(found[e.Service], fmt.Sprintf("%s:%d", bridgeName(d.plan.App), e.Port))
		}
	}
	return found
}

func (d *deployment) reconfigure(change func(*bridge.Config)) error {
	folder := d.bridge(d.plan.App)
	config, err := folder.Configured()
	if err != nil {
		return err
	}
	change(&config)
	return folder.Configure(config)
}

// serve says whose copies on the other servers get visitors.
func (d *deployment) serve(ctx context.Context, release string) error {
	if err := d.reconfigure(func(c *bridge.Config) { c.Serving, c.Next = release, "" }); err != nil {
		return err
	}
	return d.pause(ctx, 2*time.Second) // the bridge looks twice a second
}

func (d *deployment) serveAgain(before string) error {
	if d.plan.Fleet == nil || !d.plan.isMain(d.id.ServerID) {
		return nil
	}
	return d.reconfigure(func(c *bridge.Config) { c.Serving, c.Next = before, "" })
}

// release tells the others how it ended. They ask until they know.
func (d *deployment) release(state string) {
	folder := d.bridge(d.plan.App)
	_ = folder.Offers(d.plan.Release, bridge.Offer{State: state})
	_ = os.RemoveAll(filepath.Dir(folder.Image("x")))
	if state != bridge.Done {
		return
	}
	_ = d.reconfigure(func(c *bridge.Config) {
		c.Entrances = slices.DeleteFunc(c.Entrances, func(e bridge.Entrance) bool {
			return !slices.ContainsFunc(d.plan.fronts(), func(s Service) bool { return s.Name == e.Service })
		})
	})
	// offers of releases that are forgotten here
	offers, _ := filepath.Glob(folder.Offer("*"))
	for _, offer := range offers {
		if !slices.ContainsFunc(d.state.Releases, func(r PastRelease) bool { return folder.Offer(r.Release) == offer }) {
			_ = os.Remove(offer)
		}
	}
}

// waitForOthers offers the release and returns when it runs on every other server.
func (d *deployment) waitForOthers(ctx context.Context) (string, []string, error) {
	folder := d.bridge(d.plan.App)
	offer := bridge.Offer{State: bridge.Ready, Environment: environmentOf(d.plan, d.state.Secret, d.secrets)}
	for _, s := range d.plan.fronts() {
		if slices.ContainsFunc(offer.Images, func(i bridge.Image) bool { return i.Name == s.Image }) {
			continue
		}
		sum := sha256.Sum256([]byte(s.Image))
		image := bridge.Image{Name: s.Image, File: hex.EncodeToString(sum[:16]) + ".tar"}
		file := folder.Image(image.File)
		if err := os.MkdirAll(filepath.Dir(file), 0o700); err != nil {
			return "", nil, err
		}
		if _, err := d.docker(ctx, "save", "--output", file, s.Image); err != nil {
			return "", logOf(err), err
		}
		offer.Images = append(offer.Images, image)
	}
	if err := folder.Offers(d.plan.Release, offer); err != nil {
		return "", nil, err
	}
	if err := d.reconfigure(func(c *bridge.Config) { c.Next = d.plan.Release }); err != nil {
		return "", nil, err
	}
	deadline := d.now().Add(othersTake)
	for _, s := range d.plan.Fleet.Others {
		for {
			word, err := folder.Said(d.plan.Release, s.ID)
			if err != nil {
				return "", nil, err
			}
			if word != nil && !word.OK {
				return "", nil, fmt.Errorf("%s: %s", s.Name, limit(word.Message, 500))
			}
			if word != nil {
				break
			}
			if d.now().After(deadline) {
				return "", nil, fmt.Errorf("%s did not say anything about this release. Is it on, and can it reach port %d of this server?", s.Name, d.plan.Fleet.Port)
			}
			if err := d.pause(ctx, lookForNews); err != nil {
				return "", nil, err
			}
		}
	}
	if err := d.tryTheWay(ctx); err != nil {
		return "", nil, err
	}
	n := len(d.plan.Fleet.Others)
	return fmt.Sprintf("The release runs on %d other %s", n, plural(n, "server", "servers")), nil, nil
}

// tryTheWay asks the copies on the other servers from here, the way visitors will get there.
func (d *deployment) tryTheWay(ctx context.Context) error {
	config, err := d.bridge(d.plan.App).Configured()
	if err != nil {
		return err
	}
	between, err := d.docker(ctx, "inspect", "--format", `{{(index .NetworkSettings.Networks "`+proxyNetwork+`").IPAddress}}`, bridgeName(d.plan.App)+"-bridge-1")
	if err != nil {
		return err
	}
	visitor, deadline := web.Client(5*time.Second), d.now().Add(waitForVisitor)
	for _, e := range config.Entrances {
		at := slices.IndexFunc(d.plan.Services, func(s Service) bool { return s.Name == e.Service && s.Port != 0 })
		if at < 0 {
			continue
		}
		address := fmt.Sprintf("http://%s%s", hostPort(between, e.Port+bridge.NextDoor), d.plan.Services[at].HealthPath)
		for {
			err := answers(ctx, visitor, address, d.host())
			if err == nil {
				break
			}
			if d.now().After(deadline) {
				name := d.plan.Fleet.Others[slices.IndexFunc(d.plan.Fleet.Others, func(s FleetServer) bool { return s.ID == e.Peer })].Name
				return fmt.Errorf("%s runs the release, but %s cannot be reached there from here: %w", name, e.Service, err)
			}
			if err := d.pause(ctx, time.Second); err != nil {
				return err
			}
		}
	}
	return nil
}

func plural(n int, one, many string) string {
	if n == 1 {
		return one
	}
	return many
}

// ───────────────────────── another server ─────────────────────────

// join is the part of a server that is not the main one.
func (d *deployment) join(ctx context.Context) ([]Thing, error) {
	const name, code = "SERVERS", "OTHER_SERVER_FAILED"
	note := func(text string) { d.tell(StepReport{Step: name, Status: "RUNNING", Message: text}) }
	note("Waits for " + d.plan.Fleet.Main.Name)
	fail := func(err error) ([]Thing, error) {
		d.tell(StepReport{Step: name, Status: "FAILED", Message: err.Error(), Log: logOf(err)})
		return nil, &problem{code: code, step: name, err: err}
	}
	if err := d.prepareOther(ctx); err != nil {
		return fail(err)
	}
	main := d.bridge(d.plan.App).Caller()
	offer, err := d.ask(ctx, main, mainTakes, func(state string) bool { return state != bridge.Wait })
	if err != nil {
		return fail(err)
	}
	if offer.State != bridge.Ready {
		return fail(fmt.Errorf("%s did not finish this release", d.plan.Fleet.Main.Name))
	}
	file, err := d.takeOver(ctx, main, offer, note)
	word := bridge.Word{OK: err == nil}
	if err != nil {
		word.Message = err.Error()
	}
	if said := d.say(ctx, main, word); err == nil {
		err = said
	}
	if err == nil {
		note("Runs next to the release before; waits for the others")
		offer, err = d.ask(ctx, main, verdictIn, func(state string) bool { return state == bridge.Done || state == bridge.Gone })
		if err == nil && offer.State == bridge.Gone {
			err = fmt.Errorf("%s took the release back", d.plan.Fleet.Main.Name)
		}
	}
	if err != nil {
		return fail(d.leaveOut(ctx, file, err))
	}
	if err := errors.Join(d.stopOthers(ctx), d.runOnly(d.plan.Release), d.settle(ctx)); err != nil {
		return fail(err)
	}
	d.tell(StepReport{Step: name, Status: "SUCCESS", Message: "Has visitors"})
	return d.things(ctx), nil
}

func (d *deployment) prepareOther(ctx context.Context) error {
	if _, err := d.ensureDocker(ctx); err != nil {
		return err
	}
	if err := errors.Join(d.ensureNetworks(ctx), d.ensureShared(ctx)); err != nil {
		return err
	}
	d.state.Title = d.plan.Title
	if err := d.saveApp(d.plan.App, d.state); err != nil {
		return err
	}
	return d.openBridge(ctx)
}

// ask repeats a question to the main server until its answer is one that counts.
func (d *deployment) ask(ctx context.Context, main bridge.Caller, atMost time.Duration, counts func(state string) bool) (bridge.Offer, error) {
	began, heard := d.now(), false
	for {
		offer, err := main.Offer(ctx, d.plan.Release)
		if err == nil && counts(offer.State) {
			return offer, nil
		}
		heard = heard || err == nil
		waited := d.now().Sub(began)
		if err != nil && (waited > atMost || (!heard && waited > noContactFor)) {
			return offer, err
		}
		if waited > atMost {
			return offer, fmt.Errorf("%s did not come to an end with this release", d.plan.Fleet.Main.Name)
		}
		if err := d.pause(ctx, lookForNews); err != nil {
			return offer, err
		}
	}
}

func (d *deployment) say(ctx context.Context, main bridge.Caller, word bridge.Word) error {
	var err error
	for range 5 {
		if err = main.Say(ctx, d.plan.Release, word); err == nil {
			return nil
		}
		if d.pause(ctx, lookForNews) != nil {
			break
		}
	}
	return err
}

// takeOver starts the release here, next to the one before.
func (d *deployment) takeOver(ctx context.Context, main bridge.Caller, offer bridge.Offer, note func(string)) (string, error) {
	for _, s := range d.plan.fronts() {
		if _, err := d.docker(ctx, "image", "inspect", "--format", "{{.Id}}", s.Image); err == nil {
			continue
		}
		at := slices.IndexFunc(offer.Images, func(i bridge.Image) bool { return i.Name == s.Image })
		if at < 0 {
			return "", fmt.Errorf("%s has no image of %s for this server", d.plan.Fleet.Main.Name, s.Name)
		}
		note("Fetches the image of " + s.Name)
		if err := d.fetchImage(ctx, main, offer.Images[at].File); err != nil {
			return "", fmt.Errorf("the image of %s did not arrive: %w", s.Name, err)
		}
	}
	note("Starts the release")
	file, err := d.writeServices(d.plan.fronts(), offer.Environment)
	if err != nil {
		return "", err
	}
	if err := d.begin(ctx, file); err != nil {
		return file, err
	}
	return file, d.reconfigure(func(c *bridge.Config) {
		for _, s := range d.plan.fronts() {
			c.Copies = append(c.Copies, bridge.Copy{
				Release: d.plan.Release, Service: s.Name,
				Address: fmt.Sprintf("%s:%d", upstream(d.plan.App, d.plan.Release, s.Name), s.Port),
			})
		}
	})
}

func (d *deployment) fetchImage(ctx context.Context, main bridge.Caller, file string) error {
	image, err := main.Image(ctx, d.plan.Release, file)
	if err != nil {
		return err
	}
	defer image.Close()
	return d.run(ctx, image, nil, "docker", "load", "--quiet")
}

func (d *deployment) runOnly(release string) error {
	return d.reconfigure(func(c *bridge.Config) {
		c.Copies = slices.DeleteFunc(c.Copies, func(one bridge.Copy) bool { return one.Release != release })
	})
}

// leaveOut takes the new release away again; the one before never stopped.
func (d *deployment) leaveOut(ctx context.Context, file string, cause error) error {
	ctx, stop := context.WithTimeout(context.WithoutCancel(ctx), 5*time.Minute)
	defer stop()
	err := d.reconfigure(func(c *bridge.Config) {
		c.Copies = slices.DeleteFunc(c.Copies, func(one bridge.Copy) bool { return one.Release == d.plan.Release })
	})
	err = errors.Join(err, d.removeContainers(ctx, func(release string) bool { return release == d.plan.Release }))
	if file != "" {
		_ = os.RemoveAll(filepath.Dir(file))
	}
	return errors.Join(cause, err)
}

// closeBridge ends what is left of the time when the environment had other servers.
func (d *deployment) closeBridge(ctx context.Context) {
	if _, err := os.Stat(d.appFile(d.plan.App, "bridge")); err != nil {
		return
	}
	_, _ = d.docker(ctx, "compose", "-f", d.appFile(d.plan.App, "bridge.json"), "down")
	_ = os.RemoveAll(d.appFile(d.plan.App, "bridge"))
	_ = os.Remove(d.appFile(d.plan.App, "bridge.json"))
}
