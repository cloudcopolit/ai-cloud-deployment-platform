package agent

import (
	"bufio"
	"context"
	"os"
	"path/filepath"
	"runtime"
	"sort"
	"strconv"
	"strings"
	"syscall"
)

const ownProcess = "cloudpilot"

func (h *Host) facts(ctx context.Context) Facts {
	release := osRelease(filepath.Join(h.root, "etc/os-release"))
	name, _ := os.Hostname()
	total, free := disk(h.root)
	docker, compose := h.dockerVersions(ctx)
	return Facts{
		Hostname:    limit(name, 100),
		OS:          limit(release["ID"], 100),
		OSVersion:   limit(release["VERSION_ID"], 100),
		OSName:      limit(release["PRETTY_NAME"], 100),
		Arch:        runtime.GOARCH,
		CPUs:        runtime.NumCPU(),
		MemoryMB:    memoryMB(filepath.Join(h.root, "proc/meminfo")),
		DiskTotalGB: total,
		DiskFreeGB:  free,
		Docker:      docker,
		Compose:     compose,
		Can:         []string{"fleet"},
		Listeners:   listeners(filepath.Join(h.root, "proc"), h.proxyPorts()),
	}
}

func osRelease(path string) map[string]string {
	values := map[string]string{}
	raw, err := os.ReadFile(path)
	if err != nil {
		return values
	}
	for _, line := range strings.Split(string(raw), "\n") {
		if name, value, ok := strings.Cut(line, "="); ok {
			values[name] = strings.Trim(value, `"'`)
		}
	}
	return values
}

func memoryMB(path string) int {
	raw, err := os.ReadFile(path)
	if err != nil {
		return 0
	}
	for _, line := range strings.Split(string(raw), "\n") {
		if fields := strings.Fields(line); len(fields) > 1 && fields[0] == "MemTotal:" {
			kb, _ := strconv.Atoi(fields[1])
			return kb / 1024
		}
	}
	return 0
}

// disk is the space where Docker keeps its images, or where it will.
func disk(root string) (total, free float64) {
	const gb = 1 << 30
	for _, path := range []string{"var/lib/docker", ""} {
		var stat syscall.Statfs_t
		if syscall.Statfs(filepath.Join(root, path), &stat) == nil {
			size := float64(stat.Bsize)
			return round(float64(stat.Blocks) * size / gb), round(float64(stat.Bavail) * size / gb)
		}
	}
	return 0, 0
}

func round(value float64) float64 { return float64(int(value*10)) / 10 }

// listeners reads the open TCP ports and who holds them from /proc. Ports of CloudPilot's own
// proxy are marked: they are not in the way.
func listeners(proc string, own map[int]bool) []Listener {
	sockets := map[string]int{} // inode -> port
	for _, table := range []string{"net/tcp", "net/tcp6"} {
		file, err := os.Open(filepath.Join(proc, table))
		if err != nil {
			continue
		}
		lines := bufio.NewScanner(file)
		for lines.Scan() {
			fields := strings.Fields(lines.Text())
			if len(fields) < 10 || fields[3] != "0A" { // 0A: listening
				continue
			}
			_, port, _ := strings.Cut(fields[1], ":")
			if number, err := strconv.ParseInt(port, 16, 32); err == nil {
				sockets[fields[9]] = int(number)
			}
		}
		file.Close()
	}
	holders := map[int]string{}
	for _, port := range sockets {
		holders[port] = ""
	}
	links, _ := filepath.Glob(filepath.Join(proc, "[0-9]*/fd/*"))
	for _, link := range links {
		target, err := os.Readlink(link)
		if err != nil || !strings.HasPrefix(target, "socket:[") {
			continue
		}
		port, listening := sockets[strings.TrimSuffix(strings.TrimPrefix(target, "socket:["), "]")]
		if !listening || holders[port] != "" {
			continue
		}
		name, _ := os.ReadFile(filepath.Join(filepath.Dir(filepath.Dir(link)), "comm"))
		holders[port] = strings.TrimSpace(string(name))
	}
	found := make([]Listener, 0, len(holders))
	for port, process := range holders {
		// Docker holds a published port under its own name, or under none at all
		if own[port] && (process == "docker-proxy" || process == "") {
			process = ownProcess
		}
		found = append(found, Listener{Port: port, Process: limit(process, 100)})
	}
	sort.Slice(found, func(i, j int) bool { return found[i].Port < found[j].Port })
	return found[:min(len(found), 500)]
}
