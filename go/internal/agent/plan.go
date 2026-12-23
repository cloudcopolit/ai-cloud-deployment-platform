package agent

import (
	"errors"
	"fmt"
	"net/netip"
	"path"
	"regexp"
	"strings"
)

// Plan describes one environment completely. The same shape is written by CloudPilot
// (backend/app/servers/plan.py). There is no field for a command of the server, a folder to
// mount or a port to open for a service, so an order cannot ask for one.
type Plan struct {
	Version         int               `json:"version"`
	App             string            `json:"app"`
	Title           string            `json:"title"`
	Release         string            `json:"release"`
	Commit          string            `json:"commit"`
	ProxyImage      string            `json:"proxy_image"`
	Site            Site              `json:"site"`
	Source          *Source           `json:"source"`
	Builds          []Build           `json:"builds"`
	Services        []Service         `json:"services"`
	Environment     map[string]string `json:"environment"`
	Secrets         map[string]string `json:"secrets"`
	ReleaseCommands []ReleaseCommand  `json:"release_commands"`
	Database        *Database         `json:"database"`
	Cache           *Cache            `json:"cache"`
	Fleet           *Fleet            `json:"fleet"` // nil: one server
}

// Site is how the environment is reached from outside: by its domain, or by a port of the server.
type Site struct {
	URL     string   `json:"url"`
	Domain  string   `json:"domain"`
	Port    int      `json:"port"`
	Allowed []string `json:"allowed"` // empty: everybody
	Routes  []Route  `json:"routes"`  // the longest path first
}

type Route struct {
	Path    string `json:"path"`
	Strip   bool   `json:"strip"`
	Service string `json:"service"`
}

type Source struct {
	SHA256 string `json:"sha256"`
	Size   int64  `json:"size"`
}

type Build struct {
	Image      string            `json:"image"`
	Context    string            `json:"context"`
	Dockerfile string            `json:"dockerfile"`
	Args       map[string]string `json:"args"`
}

type Service struct {
	Name       string   `json:"name"`
	Image      string   `json:"image"`
	Command    []string `json:"command"`
	Port       int      `json:"port"` // 0: a worker
	HealthPath string   `json:"health_path"`
	CPUs       float64  `json:"cpus"`
	MemoryMB   int      `json:"memory_mb"`
	Copies     int      `json:"copies"` // on this server; what answers visitors runs on each
	Most       int      `json:"most"`   // as many as the agent may start when they are busy; 0: never more
}

type ReleaseCommand struct {
	Service string `json:"service"`
	Command string `json:"command"`
}

type Database struct {
	Engine     string `json:"engine"`
	Image      string `json:"image"`
	BackupDays int    `json:"backup_days"`
}

type Cache struct {
	Image string `json:"image"`
}

var (
	appName      = regexp.MustCompile(`^cp-[0-9a-f]{8}$`)
	releaseName  = regexp.MustCompile(`^[0-9a-f]{8}$`)
	serviceName  = regexp.MustCompile(`^[a-z][a-z0-9_-]{0,63}$`)
	variableName = regexp.MustCompile(`^[A-Za-z_][A-Za-z0-9_]{0,127}$`)
	routePath    = regexp.MustCompile(`^/[A-Za-z0-9._~/-]{0,200}$`)
	domainName   = regexp.MustCompile(`^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$`)
	ownImage     = regexp.MustCompile(`^cloudpilot/(cp-[0-9a-f]{8})/[a-z0-9]+(-[a-z0-9]+)*:[A-Za-z0-9._-]{1,128}$`)
	pinnedImage  = regexp.MustCompile(`^[a-z0-9][a-z0-9.:/_-]*(:[A-Za-z0-9._-]+)?@sha256:[0-9a-f]{64}$`)
)

const (
	mostServices = 30
	mostCopies   = 20 // of one service on one server
	lowestPort   = 1024
)

// Validate refuses everything this agent does not expect. CloudPilot checks its plans too; this
// is the last look before something changes here.
func (p *Plan) Validate() error {
	if p.Version != 1 && (p.Version != 2 || p.Fleet == nil) {
		return errors.New("this agent is too old for the plan; update it")
	}
	if !appName.MatchString(p.App) || !releaseName.MatchString(p.Release) {
		return errors.New("the plan has no valid name")
	}
	if len(p.Services) == 0 || len(p.Services) > mostServices {
		return fmt.Errorf("a plan has between 1 and %d services", mostServices)
	}
	if !pinnedImage.MatchString(p.ProxyImage) {
		return errors.New("the proxy's image is not pinned to a digest")
	}
	services, err := p.checkServices()
	if err != nil {
		return err
	}
	if err := p.Site.check(services); err != nil {
		return err
	}
	if p.Fleet != nil {
		if err := p.Fleet.check(p.Site); err != nil {
			return err
		}
	}
	for _, names := range []map[string]string{p.Environment, p.Secrets} {
		for name := range names {
			if !variableName.MatchString(name) {
				return fmt.Errorf("%q cannot be the name of a variable", name)
			}
		}
	}
	for _, c := range p.ReleaseCommands {
		if _, known := services[c.Service]; !known || c.Command == "" {
			return fmt.Errorf("a release command for %q, which does not exist", c.Service)
		}
	}
	return p.checkImages()
}

func (p *Plan) checkServices() (map[string]Service, error) {
	services := make(map[string]Service, len(p.Services))
	for _, s := range p.Services {
		owner := ownImage.FindStringSubmatch(s.Image)
		switch {
		case !serviceName.MatchString(s.Name):
			return nil, fmt.Errorf("%q cannot be the name of a service", s.Name)
		case services[s.Name].Name != "":
			return nil, fmt.Errorf("two services are called %s", s.Name)
		case owner == nil || owner[1] != p.App:
			return nil, fmt.Errorf("%s runs an image that is not of this environment", s.Name)
		case s.MemoryMB < 64 || s.CPUs <= 0 || s.Copies < 1 || s.Copies > mostCopies || s.Most > mostCopies || (s.Most != 0 && s.Most < s.Copies):
			return nil, fmt.Errorf("%s has no valid size", s.Name)
		case s.Port < 0 || s.Port > 65535 || (s.Port > 0 && !strings.HasPrefix(s.HealthPath, "/")):
			return nil, fmt.Errorf("%s has no valid port", s.Name)
		}
		services[s.Name] = s
	}
	return services, nil
}

func (s *Site) check(services map[string]Service) error {
	if len(s.Routes) == 0 {
		return nil
	}
	if s.Domain != "" && !domainName.MatchString(s.Domain) {
		return fmt.Errorf("%q is not a domain", s.Domain)
	}
	if s.Domain == "" && (s.Port < lowestPort || s.Port > 65535) {
		return fmt.Errorf("port %d cannot be used", s.Port)
	}
	for _, allowed := range s.Allowed {
		if _, err := netip.ParsePrefix(allowed); err != nil {
			return fmt.Errorf("%q is not a range of addresses", allowed)
		}
	}
	for _, route := range s.Routes {
		if !routePath.MatchString(route.Path) || services[route.Service].Port == 0 {
			return fmt.Errorf("the path %q leads nowhere", route.Path)
		}
	}
	return nil
}

func (p *Plan) checkImages() error {
	for _, b := range p.Builds {
		owner := ownImage.FindStringSubmatch(b.Image)
		if owner == nil || owner[1] != p.App {
			return errors.New("a build makes an image that is not of this environment")
		}
		if !inside(b.Context) || !inside(b.Dockerfile) {
			return errors.New("a build uses files outside the repository")
		}
		for name := range b.Args {
			if !variableName.MatchString(name) {
				return fmt.Errorf("%q cannot be a build argument", name)
			}
		}
	}
	if p.Database != nil {
		if _, known := engines[p.Database.Engine]; !known {
			return fmt.Errorf("this agent does not know the database %q", p.Database.Engine)
		}
		if !pinnedImage.MatchString(p.Database.Image) {
			return errors.New("the database's image is not pinned to a digest")
		}
	}
	if p.Cache != nil && !pinnedImage.MatchString(p.Cache.Image) {
		return errors.New("the cache's image is not pinned to a digest")
	}
	return nil
}

// inside: a path of the repository that does not leave it.
func inside(name string) bool {
	clean := path.Clean(name)
	return name != "" && !path.IsAbs(name) && clean != ".." && !strings.HasPrefix(clean, "../")
}
