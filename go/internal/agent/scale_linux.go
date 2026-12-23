package agent

import (
	"context"
	"fmt"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

// learnCopies looks how many copies of the present release run: a busy application must not shrink
// because a new version comes.
func (d *deployment) learnCopies(ctx context.Context) {
	d.start, d.healthy = map[string]int{}, map[string]string{}
	for name := range d.state.Scale {
		running, err := d.runningCopies(ctx, d.plan.App, d.state.Release, name)
		if err == nil {
			d.start[name] = running
		}
	}
}

func (h *Host) runningCopies(ctx context.Context, app, release, service string) (int, error) {
	found, err := h.lines(ctx, "ps", "--quiet", "--filter", "label="+labelApp+"="+app,
		"--filter", "label="+labelRelease+"="+release, "--filter", "label="+labelService+"="+service)
	return len(found), err
}

// scale starts or stops copies of what may grow. It never works next to a deployment, and never
// takes the memory that the server itself needs.
func (w *watcher) scale(ctx context.Context) {
	if len(w.recent) == 0 || !w.host.busy.TryLock() {
		return
	}
	defer w.host.busy.Unlock()
	if w.scaled == nil {
		w.scaled = map[string]time.Time{}
	}
	for app := range w.recent[len(w.recent)-1].Apps {
		state, err := w.host.loadApp(app)
		if err != nil {
			continue
		}
		for service, may := range state.Scale {
			w.scaleOne(ctx, app, state.Release, service, may)
		}
	}
}

func (w *watcher) scaleOne(ctx context.Context, app, release, service string, may Scale) {
	var minutes []usage
	for _, minute := range w.recent {
		if used, ok := minute.Apps[app].Services[service]; ok {
			minutes = append(minutes, used)
		}
	}
	if len(minutes) == 0 {
		return
	}
	name, now := app+"/"+service, minutes[len(minutes)-1].Copies
	wanted := may.wanted(minutes, w.host.now().Sub(w.scaled[name]))
	if room := (availableMB(w.host.root) - keepFreeMB) / max(may.MemoryMB, 1); wanted > now {
		wanted = now + min(wanted-now, max(room, 0))
	}
	if wanted == now {
		return
	}
	w.scaled[name] = w.host.now()
	file := w.host.appFile(app, "releases", release, "compose.json")
	args := append(upCommand(file), "--no-recreate", "--scale", fmt.Sprintf("%s=%d", service, wanted), service)
	if _, err := w.host.docker(ctx, args...); err != nil {
		w.tell("the number of copies could not be changed", "app", app, "service", service, "error", err)
		return
	}
	w.tell("copies", "app", app, "service", service, "from", now, "to", wanted)
}

func availableMB(root string) int {
	raw, err := os.ReadFile(filepath.Join(root, "proc/meminfo"))
	if err != nil {
		return 0
	}
	for _, line := range strings.Split(string(raw), "\n") {
		if f := strings.Fields(line); len(f) > 1 && f[0] == "MemAvailable:" {
			kb, _ := strconv.Atoi(f[1])
			return kb / 1024
		}
	}
	return 0
}
