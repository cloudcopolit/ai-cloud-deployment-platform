package agent

import "time"

// Scale is how many copies of a service the agent may run on this server without asking. A person
// approved both numbers with the plan.
type Scale struct {
	Least    int `json:"least"`
	Most     int `json:"most"`
	MemoryMB int `json:"memory_mb"` // of one copy
}

const (
	busyAt     = 75.0 // percent of its processor share, for two minutes
	calmBelow  = 50.0 // what the others would have after one copy is gone
	upAgain    = 2 * time.Minute
	downAgain  = 10 * time.Minute
	calmFor    = 10 // minutes
	keepFreeMB = 256
)

// scaleOf lists what may grow on this server; on the other servers of a fleet no worker runs.
func scaleOf(p *Plan, server string) map[string]Scale {
	here := p.Services
	if !p.isMain(server) {
		here = p.fronts()
	}
	found := map[string]Scale{}
	for _, s := range here {
		if s.Most > s.Copies {
			found[s.Name] = Scale{Least: s.Copies, Most: s.Most, MemoryMB: s.MemoryMB}
		}
	}
	return found
}

// wanted is how many copies there should be after these minutes, oldest first. It goes up soon and
// down late, one step at a time in quiet times.
func (s Scale) wanted(minutes []usage, since time.Duration) int {
	if len(minutes) == 0 {
		return s.Least
	}
	now := minutes[len(minutes)-1].Copies
	if now < s.Least || now == 0 { // something is broken or starting: not a question of load
		return max(now, s.Least)
	}
	if len(minutes) >= 2 && since >= upAgain && now < s.Most {
		last := minutes[len(minutes)-2:]
		if (last[0].CPU+last[1].CPU)/2 >= busyAt {
			return min(s.Most, now+max(1, now/2))
		}
	}
	if len(minutes) < calmFor || since < downAgain || now <= s.Least {
		return min(now, s.Most)
	}
	for _, minute := range minutes[len(minutes)-calmFor:] {
		if minute.CPU*float64(minute.Copies)/float64(now-1) >= calmBelow {
			return min(now, s.Most)
		}
	}
	return now - 1
}
