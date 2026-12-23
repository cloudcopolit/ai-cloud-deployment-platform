package agent

import (
	"bytes"
	"context"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync"
	"time"

	"github.com/cloudcopolit/ai-cloud-deployment-platform/go/internal/web"
)

const (
	folder       = "opt/cloudpilot"
	backupFolder = "var/backups/cloudpilot"
	// lines of a program's output that are kept for the page
	logLines = 60
)

// Host is the machine: its folders and the programs the agent starts on it. The agent starts
// docker and, to install it, the package manager. Their names and arguments are written in this
// package; an order only fills in names that were checked.
type Host struct {
	root string // "/" outside of tests
	// run starts a program; tests replace it. The output is both streams together.
	run   func(ctx context.Context, in io.Reader, out io.Writer, name string, args ...string) error
	pause func(context.Context, time.Duration) error
	now   func() time.Time
	// a deployment works alone; whoever changes the number of copies has to wait
	busy sync.Mutex
}

// NewHost is this machine.
func NewHost() *Host { return &Host{root: "/", run: start, pause: web.Sleep, now: time.Now} }

func (h *Host) path(parts ...string) string {
	return filepath.Join(append([]string{h.root, folder}, parts...)...)
}

func (h *Host) backups(app string) string { return filepath.Join(h.root, backupFolder, app) }

func start(ctx context.Context, in io.Reader, out io.Writer, name string, args ...string) error {
	program := exec.CommandContext(ctx, name, args...)
	// ask first, so a build or a dump can clean up behind itself
	program.Cancel = func() error { return program.Process.Signal(os.Interrupt) }
	program.WaitDelay = 20 * time.Second
	program.Stdin = in
	var problems transcript
	program.Stdout, program.Stderr = out, &problems
	switch out.(type) {
	case nil:
		program.Stdout = &problems
	case *keeper: // the log of a container is both streams, in the order they were written
		program.Stderr = out
	}
	program.Env = append(os.Environ(), "DEBIAN_FRONTEND=noninteractive", "BUILDKIT_PROGRESS=plain", "COMPOSE_PROGRESS=plain")
	if err := program.Run(); err != nil {
		return &Failure{Program: name, Log: problems.tail(), Err: err}
	}
	if into, ok := out.(*transcript); ok {
		_, _ = into.Write(problems.end)
	}
	return nil
}

// Failure is a program that did not succeed, with the end of what it said.
type Failure struct {
	Program string
	Log     []string
	Err     error
}

func (f *Failure) Error() string {
	if len(f.Log) == 0 {
		return fmt.Sprintf("%s: %v", f.Program, f.Err)
	}
	return f.Log[len(f.Log)-1]
}

func (f *Failure) Unwrap() error { return f.Err }

func logOf(err error) []string {
	var failure *Failure
	if errors.As(err, &failure) {
		return failure.Log
	}
	return nil
}

// transcript keeps the end of what a program says, however long it talks.
type transcript struct{ end []byte }

const transcriptSize = 128 << 10

func (t *transcript) Write(p []byte) (int, error) {
	t.end = append(t.end, p...)
	if extra := len(t.end) - transcriptSize; extra > 0 {
		t.end = append(t.end[:0], t.end[extra:]...)
	}
	return len(p), nil
}

func (t *transcript) tail() []string { return tail(string(t.end)) }

func tail(text string) []string {
	var lines []string
	for _, line := range strings.Split(text, "\n") {
		// progress bars overwrite their line; only its last state counts
		if i := strings.LastIndexByte(line, '\r'); i >= 0 && i < len(line)-1 {
			line = line[i+1:]
		}
		if line = strings.TrimRight(line, " \t\r"); line != "" {
			lines = append(lines, limit(line, 500))
		}
	}
	return lines[max(0, len(lines)-logLines):]
}

// docker runs one docker command and returns what it printed.
func (h *Host) docker(ctx context.Context, args ...string) (string, error) {
	var out bytes.Buffer
	err := h.run(ctx, nil, &out, "docker", args...)
	return strings.TrimSpace(out.String()), err
}

// lines runs one docker command that prints a list.
func (h *Host) lines(ctx context.Context, args ...string) ([]string, error) {
	out, err := h.docker(ctx, args...)
	return strings.Fields(out), err
}

func (h *Host) dockerVersions(ctx context.Context) (engine, compose string) {
	engine, err := h.docker(ctx, "version", "--format", "{{.Server.Version}}")
	if err != nil {
		return "", ""
	}
	compose, err = h.docker(ctx, "compose", "version", "--short")
	if err != nil {
		compose = ""
	}
	return limit(engine, 100), limit(compose, 100)
}

// ───────────────────────── installing Docker ─────────────────────────

const packages = "docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin"

// Docker's own repositories, by the ID in /etc/os-release.
var (
	aptSystems = map[string]bool{"ubuntu": true, "debian": true}
	dnfSystems = map[string]string{"rhel": "rhel", "rocky": "centos", "almalinux": "centos"}
)

// ensureDocker returns what it did, in words. A Docker that is there stays as it is.
func (h *Host) ensureDocker(ctx context.Context) (string, error) {
	engine, compose := h.dockerVersions(ctx)
	if engine != "" && compose != "" {
		return "Docker " + engine + " is there", nil
	}
	if engine != "" {
		return "", errors.New("Docker is installed without its Compose plugin. Install the package docker-compose-plugin and deploy again")
	}
	release := osRelease(filepath.Join(h.root, "etc/os-release"))
	var err error
	switch id := release["ID"]; {
	case aptSystems[id]:
		err = h.installWithApt(ctx, id, release["VERSION_CODENAME"])
	case dnfSystems[id] != "":
		err = h.installWithDnf(ctx, dnfSystems[id])
	default:
		err = fmt.Errorf("the agent does not know how to install Docker on %s", release["PRETTY_NAME"])
	}
	if err != nil {
		return "", err
	}
	if err := h.run(ctx, nil, nil, "systemctl", "enable", "--now", "docker"); err != nil {
		return "", err
	}
	if engine, compose = h.dockerVersions(ctx); engine == "" || compose == "" {
		return "", errors.New("Docker was installed but does not answer")
	}
	return "Docker " + engine + " was installed", nil
}

func (h *Host) installWithApt(ctx context.Context, system, codename string) error {
	if codename == "" {
		return errors.New("the name of this release is not in /etc/os-release")
	}
	const key = "etc/apt/keyrings/docker.asc"
	address := "https://download.docker.com/linux/" + system
	script := [][]string{
		{"apt-get", "update"},
		{"apt-get", "install", "-y", "ca-certificates", "curl"},
		{"install", "-m", "0755", "-d", filepath.Join(h.root, "etc/apt/keyrings")},
		{"curl", "-fsSL", "--proto", "=https", "--retry", "3", "-o", filepath.Join(h.root, key), address + "/gpg"},
		{"chmod", "a+r", filepath.Join(h.root, key)},
	}
	if err := h.all(ctx, script); err != nil {
		return err
	}
	line := fmt.Sprintf("deb [signed-by=/%s] %s %s stable\n", key, address, codename)
	if err := writeFile(filepath.Join(h.root, "etc/apt/sources.list.d/docker.list"), []byte(line), 0o644); err != nil {
		return err
	}
	install := append([]string{"apt-get", "install", "-y"}, strings.Fields(packages)...)
	return h.all(ctx, [][]string{{"apt-get", "update"}, install})
}

func (h *Host) installWithDnf(ctx context.Context, system string) error {
	address := "https://download.docker.com/linux/" + system
	repository := fmt.Sprintf("[docker-ce-stable]\nname=Docker CE Stable\nbaseurl=%s/$releasever/$basearch/stable\nenabled=1\ngpgcheck=1\ngpgkey=%s/gpg\n", address, address)
	if err := writeFile(filepath.Join(h.root, "etc/yum.repos.d/docker-ce.repo"), []byte(repository), 0o644); err != nil {
		return err
	}
	return h.all(ctx, [][]string{append([]string{"dnf", "install", "-y"}, strings.Fields(packages)...)})
}

func (h *Host) all(ctx context.Context, commands [][]string) error {
	for _, c := range commands {
		if err := h.run(ctx, nil, nil, c[0], c[1:]...); err != nil {
			return err
		}
	}
	return nil
}
