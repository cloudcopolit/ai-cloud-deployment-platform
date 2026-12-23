package agent

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io/fs"
	"maps"
	"os"
	"slices"
	"strings"
	"time"
)

// One proxy (Caddy) answers for every environment of the server. It is the only container with
// open ports, and it gets and renews the certificates of the domains by itself.

type sites struct {
	Image string               `json:"image"`
	Apps  map[string]siteEntry `json:"apps"`
}

type siteEntry struct {
	Site    Site   `json:"site"`
	Release string `json:"release"`
	// port of every service that has a route
	Ports map[string]int `json:"ports"`
	// more copies on other servers: where the bridge leads to them, by service
	Others map[string][]string `json:"others,omitempty"`
	Health map[string]question `json:"health,omitempty"`
}

func entryOf(p *Plan) siteEntry {
	ports := map[string]int{}
	for _, s := range p.Services {
		if s.Port != 0 {
			ports[s.Name] = s.Port
		}
	}
	return siteEntry{Site: p.Site, Release: p.Release, Ports: ports}
}

func (h *Host) loadSites() (sites, error) {
	known := sites{Apps: map[string]siteEntry{}}
	err := readJSON(h.path("proxy", "sites.json"), &known)
	if errors.Is(err, fs.ErrNotExist) {
		err = nil
	}
	return known, err
}

func (s *sites) ports() []int {
	open := map[int]bool{}
	for _, entry := range s.Apps {
		if entry.Site.Domain != "" {
			open[80], open[443] = true, true
		} else {
			open[entry.Site.Port] = true
		}
	}
	return slices.Sorted(maps.Keys(open))
}

func (h *Host) proxyPorts() map[int]bool {
	known, err := h.loadSites()
	open := map[int]bool{}
	if err == nil {
		for _, port := range known.ports() {
			open[port] = true
		}
	}
	return open
}

// caddyfile writes only values that Validate has checked.
func (s *sites) caddyfile() string {
	var b strings.Builder
	b.WriteString("{\n\tadmin localhost:2019\n\tlog {\n\t\tlevel WARN\n\t}\n}\n")
	for _, app := range slices.Sorted(maps.Keys(s.Apps)) {
		entry := s.Apps[app]
		address := entry.Site.Domain
		if address == "" {
			address = fmt.Sprintf("http://:%d", entry.Site.Port)
		}
		fmt.Fprintf(&b, "\n# %s\n%s {\n\tencode zstd gzip\n\theader -Server\n", app, address)
		// status and duration of each request, to count them; nothing about who sent it or for what
		fmt.Fprintf(&b, "\tlog {\n\t\toutput file /var/log/caddy/%s.log {\n\t\t\troll_size 10MiB\n\t\t\troll_keep 1\n\t\t}\n", app)
		b.WriteString("\t\tformat filter {\n\t\t\twrap json\n\t\t\tfields {\n\t\t\t\trequest delete\n\t\t\t\tresp_headers delete\n\t\t\t}\n\t\t}\n\t}\n")
		// route: in this order, so the list of addresses comes before everything else
		b.WriteString("\troute {\n")
		if len(entry.Site.Allowed) > 0 {
			fmt.Fprintf(&b, "\t\t@others not remote_ip %s\n", strings.Join(entry.Site.Allowed, " "))
			b.WriteString("\t\trespond @others \"Not allowed from this address\" 403\n")
		}
		for i, route := range entry.Site.Routes {
			target := fmt.Sprintf("%s:%d", upstream(app, entry.Release, route.Service), entry.Ports[route.Service])
			path := strings.TrimSuffix(route.Path, "/")
			switch {
			case path == "":
				b.WriteString("\t\thandle {\n")
			case route.Strip:
				fmt.Fprintf(&b, "\t\tredir %s %s/\n\t\thandle_path %s/* {\n", path, path, path)
			default:
				fmt.Fprintf(&b, "\t\t@path%d path %s %s/*\n\t\thandle @path%d {\n", i, path, path, i)
			}
			b.WriteString(entry.lead(route.Service, target))
		}
		b.WriteString("\t}\n}\n")
	}
	return b.String()
}

// question is how the proxy finds out whether a copy is well.
type question struct {
	Path   string `json:"path"`
	Status string `json:"status"` // what a healthy one answers with: 2xx, or 3xx when it sends people on
}

// lead is how visitors get to one service. With copies on other servers they go to whoever has the
// least to do; the proxy asks each of them how it is and leaves out who does not answer.
func (e *siteEntry) lead(service, here string) string {
	others := e.Others[service]
	if len(others) == 0 {
		return fmt.Sprintf("\t\t\treverse_proxy %s\n\t\t}\n", here)
	}
	var b strings.Builder
	fmt.Fprintf(&b, "\t\t\treverse_proxy %s %s {\n", here, strings.Join(others, " "))
	b.WriteString("\t\t\t\tlb_policy least_conn\n\t\t\t\tlb_try_duration 10s\n\t\t\t\tfail_duration 10s\n")
	how := e.Health[service]
	fmt.Fprintf(&b, "\t\t\t\thealth_uri %s\n\t\t\t\thealth_status %s\n\t\t\t\thealth_interval 5s\n\t\t\t\thealth_timeout 4s\n", how.Path, how.Status)
	// some applications answer to nothing but their own name
	fmt.Fprintf(&b, "\t\t\t\thealth_headers {\n\t\t\t\t\tHost %s\n\t\t\t\t}\n\t\t\t}\n\t\t}\n", hostIn(e.Site.URL))
	return b.String()
}

func hostIn(address string) string {
	return strings.TrimPrefix(strings.TrimPrefix(address, "https://"), "http://")
}

func (h *Host) proxyFile(s *sites) ([]byte, error) {
	var published []string
	for _, port := range s.ports() {
		published = append(published, fmt.Sprintf("%d:%d", port, port))
	}
	service := harden(object{
		"image":          s.Image,
		"container_name": proxyName,
		"command":        []string{"caddy", "run", "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile"},
		"ports":          published,
		"networks":       []string{"proxy"},
		"volumes":        []string{h.path("proxy", "conf") + ":/etc/caddy:ro,z", h.path("proxy", "access") + ":/var/log/caddy:z", "data:/data", "config:/config"},
	}, map[string]string{labelService: "proxy"})
	return json.MarshalIndent(object{
		"name":     proxyName,
		"services": object{"proxy": service},
		"volumes":  object{"data": object{"name": proxyName + "-data"}, "config": object{"name": proxyName + "-config"}},
		"networks": object{"proxy": object{"external": true, "name": proxyNetwork}},
	}, "", "  ")
}

// changeSites applies one change to the proxy, or leaves everything as it was: a configuration
// the proxy does not accept is taken back.
func (h *Host) changeSites(ctx context.Context, change func(*sites)) error {
	before, err := h.loadSites()
	if err != nil {
		return err
	}
	after := sites{Image: before.Image, Apps: maps.Clone(before.Apps)}
	change(&after)
	if err := h.applySites(ctx, &after); err != nil {
		if len(before.Apps) > 0 {
			err = errors.Join(err, h.applySites(context.WithoutCancel(ctx), &before))
		}
		return fmt.Errorf("the proxy did not take the new configuration: %w", err)
	}
	return writeJSON(h.path("proxy", "sites.json"), after)
}

func (h *Host) applySites(ctx context.Context, s *sites) error {
	if len(s.Apps) == 0 { // nobody needs it; the certificates stay for the next time
		_, err := h.docker(ctx, "rm", "--force", proxyName)
		return err
	}
	content, err := h.proxyFile(s)
	if err != nil {
		return err
	}
	file := h.path("proxy", "compose.json")
	if err := writeFile(h.path("proxy", "conf", "Caddyfile"), []byte(s.caddyfile()), 0o644); err != nil {
		return err
	}
	if err := writeFile(file, content, 0o600); err != nil {
		return err
	}
	if err := os.MkdirAll(h.path("proxy", "access"), 0o700); err != nil {
		return err
	}
	// starts it, or makes it again when its image or its ports changed
	if _, err := h.docker(ctx, "compose", "-f", file, "up", "--detach", "--wait"); err != nil {
		return err
	}
	for try := 0; ; try++ {
		_, err = h.docker(ctx, "exec", proxyName, "caddy", "reload", "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile")
		// a proxy that was started just now does not listen yet
		if err == nil || try == 20 || !strings.Contains(err.Error(), "connection refused") {
			return err
		}
		select {
		case <-ctx.Done():
			return ctx.Err()
		case <-time.After(500 * time.Millisecond):
		}
	}
}
