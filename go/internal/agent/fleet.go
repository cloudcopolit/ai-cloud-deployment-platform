package agent

import (
	"crypto/ed25519"
	"errors"
	"fmt"
	"net/netip"
	"regexp"
)

// Fleet are the servers of an environment that runs on more than one (ADR-084). The main server
// has the address, the data stores and the workers. The others run more copies of what answers
// visitors, and call the main one; only that one has a port for them.
type Fleet struct {
	Port   int           `json:"port"`
	Main   FleetServer   `json:"main"`
	Others []FleetServer `json:"others"`
}

// FleetServer is one of them, with the public half of the key it has at CloudPilot.
type FleetServer struct {
	ID      string `json:"id"`
	Name    string `json:"name"`
	Key     []byte `json:"key"`
	Address string `json:"address"` // of the main server only: where the others call
}

const mostOthers = 4

var serverID = regexp.MustCompile(`^[A-Za-z0-9-]{1,64}$`)

func (f *Fleet) check(site Site) error {
	if f.Port < lowestPort || f.Port > 65535 || f.Port == site.Port {
		return fmt.Errorf("port %d cannot be used between the servers", f.Port)
	}
	if _, err := netip.ParseAddr(f.Main.Address); err != nil {
		return errors.New("the main server has no address for the others")
	}
	if len(f.Others) == 0 || len(f.Others) > mostOthers {
		return fmt.Errorf("an environment has between 1 and %d servers next to the main one", mostOthers)
	}
	seen := map[string]bool{}
	for _, s := range append([]FleetServer{f.Main}, f.Others...) {
		if !serverID.MatchString(s.ID) || seen[s.ID] || len(s.Key) != ed25519.PublicKeySize {
			return errors.New("the servers of the plan cannot be told apart")
		}
		seen[s.ID] = true
	}
	return nil
}

// isMain says which part of the plan is this server's.
func (p *Plan) isMain(server string) bool { return p.Fleet == nil || p.Fleet.Main.ID == server }

// has says whether this server is in the plan at all.
func (p *Plan) has(server string) bool {
	if p.isMain(server) {
		return true
	}
	for _, s := range p.Fleet.Others {
		if s.ID == server {
			return true
		}
	}
	return false
}

// fronts are the services that answer: they run on every server, workers on the main one only.
func (p *Plan) fronts() []Service {
	var found []Service
	for _, s := range p.Services {
		if s.Port != 0 {
			found = append(found, s)
		}
	}
	return found
}
