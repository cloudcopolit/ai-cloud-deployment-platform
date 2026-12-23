package agent

import (
	"context"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"os"
	"path/filepath"
	"runtime"
	"strings"

	"github.com/cloudcopolit/ai-cloud-deployment-platform/go/internal/release"
	"github.com/cloudcopolit/ai-cloud-deployment-platform/go/internal/web"
)

const (
	programFile = "usr/local/bin/cloudpilot-agent"
	identity    = "etc/cloudpilot/agent.json"
	unit        = "etc/systemd/system/cloudpilot-agent.service"
	service     = "cloudpilot-agent"
)

// The agent needs root for Docker and for installing it. systemd keeps the rest of the system
// out of its reach where that is possible.
const unitFile = `[Unit]
Description=CloudPilot agent
Documentation=https://github.com/cloudcopolit/ai-cloud-deployment-platform
Wants=network-online.target
After=network-online.target docker.service

[Service]
ExecStart=/` + programFile + ` run
Restart=always
RestartSec=5
# a release that is on its way ends in order
TimeoutStopSec=90
# what the docker command keeps for itself; home folders are out of reach
Environment=HOME=/` + folder + `/home DOCKER_CONFIG=/` + folder + `/docker
ProtectHome=true
PrivateTmp=true
ProtectKernelModules=true
ProtectKernelTunables=true
ProtectClock=true
RestrictRealtime=true
LockPersonality=true

[Install]
WantedBy=multi-user.target
`

func isMissing(err error) bool { return errors.Is(err, fs.ErrNotExist) }

// Identity reads who this server is.
func (h *Host) Identity() (*Identity, error) { return LoadIdentity(filepath.Join(h.root, identity)) }

// follow keeps the next key of CloudPilot on the disk before anything signed with it is believed.
func (h *Host) follow(id *Identity, next Handover) error {
	changed := *id
	if err := changed.follow(next); err != nil {
		return err
	}
	if err := writeJSON(filepath.Join(h.root, identity), &changed); err != nil {
		return err
	}
	id.CloudPilot = changed.CloudPilot
	return nil
}

// Join connects this server with the one-time key of the install command and starts the service.
func (h *Host) Join(ctx context.Context, api, token, version string, say io.Writer) error {
	address, err := web.Address(api)
	if err != nil {
		return err
	}
	if !strings.HasPrefix(token, "cps_") {
		return errors.New("that is not the key of an install command; copy the whole command from CloudPilot")
	}
	id, err := NewIdentity(address)
	if err != nil {
		return err
	}
	if err := NewLink(id, version).join(ctx, token, h.facts(ctx)); err != nil {
		return err
	}
	if _, err := keyOf(id.CloudPilot); err != nil {
		return err
	}
	if err := writeJSON(filepath.Join(h.root, identity), id); err != nil {
		return err
	}
	if err := writeFile(filepath.Join(h.root, unit), []byte(unitFile), 0o644); err != nil {
		return err
	}
	if err := h.all(ctx, [][]string{
		{"systemctl", "daemon-reload"},
		{"systemctl", "enable", service},
		{"systemctl", "restart", service},
	}); err != nil {
		return fmt.Errorf("the server is connected, but its service did not start: %w", err)
	}
	fmt.Fprintf(say, "Connected as %s. You can go back to CloudPilot.\n", id.Name)
	return nil
}

// Update puts the published agent in the place of this one, after it proved to be CloudPilot's and
// newer. The key for that was built into the agent that runs now.
func (h *Host) Update(ctx context.Context, key, version string, say io.Writer) error {
	id, err := h.Identity()
	if err != nil {
		return err
	}
	published, err := NewLink(id, version).published(ctx)
	if err != nil {
		return err
	}
	if !release.Newer(published.Version, version) {
		fmt.Fprintf(say, "Version %s is the newest.\n", version)
		return nil
	}
	archive := "cloudpilot-agent_linux_" + runtime.GOARCH + ".tar.gz"
	fresh, err := release.Program(ctx, key, published.Folder, published.Version, archive, "cloudpilot-agent")
	if err != nil {
		return fmt.Errorf("nothing was changed: %w", err)
	}
	if err := writeFile(filepath.Join(h.root, programFile), fresh, 0o755); err != nil {
		return err
	}
	if err := h.run(ctx, nil, nil, "systemctl", "restart", service); err != nil {
		return fmt.Errorf("the new agent is in place, but its service did not start: %w", err)
	}
	fmt.Fprintf(say, "Updated from %s to %s. Applications went on running.\n", version, published.Version)
	return nil
}

// Uninstall takes the agent away. The applications go on running; how to remove them is said.
func (h *Host) Uninstall(ctx context.Context, say io.Writer) error {
	_ = h.run(ctx, nil, nil, "systemctl", "disable", "--now", service)
	for _, file := range []string{unit, identity, programFile} {
		if err := os.Remove(filepath.Join(h.root, file)); err != nil && !isMissing(err) {
			return err
		}
	}
	_ = h.run(ctx, nil, nil, "systemctl", "daemon-reload")
	fmt.Fprintln(say, "The agent is gone, and CloudPilot has no access any more.")
	if apps := h.apps(); len(apps) > 0 {
		fmt.Fprintf(say, "Still running: %s. Their files are in /%s, their backups in /%s.\n", strings.Join(apps, ", "), folder, backupFolder)
	}
	return nil
}

// Status says what this server runs for CloudPilot.
func (h *Host) Status(ctx context.Context, say io.Writer) error {
	id, err := h.Identity()
	if err != nil {
		return err
	}
	fmt.Fprintf(say, "%s, connected to %s\n", id.Name, id.API)
	for _, app := range h.apps() {
		state, err := h.loadApp(app)
		if err != nil {
			return err
		}
		running, _ := h.lines(ctx, "ps", "--quiet", "--filter", "label="+labelApp+"="+app)
		fmt.Fprintf(say, "%s  %s  release %s, %d containers", app, state.Title, state.Release, len(running))
		if state.Engine != "" && !state.LastBackup.IsZero() {
			fmt.Fprintf(say, ", database saved %s", state.LastBackup.Format("2006-01-02 15:04 MST"))
		}
		fmt.Fprintln(say)
	}
	return nil
}

// Backup and Restore are for a person on this server.
func (h *Host) Backup(ctx context.Context, app string, say io.Writer) error {
	if !appName.MatchString(app) {
		return errors.New("name an environment as `cloudpilot-agent status` shows it, for example cp-1a2b3c4d")
	}
	file, err := h.backup(ctx, app, "manual")
	if err == nil {
		fmt.Fprintln(say, file)
	}
	return err
}

func (h *Host) Restore(ctx context.Context, app, file string, say io.Writer) error {
	saved, err := func() (string, error) {
		if !appName.MatchString(app) {
			return "", errors.New("name an environment as `cloudpilot-agent status` shows it, for example cp-1a2b3c4d")
		}
		return h.backup(ctx, app, "before-restore")
	}()
	if err != nil {
		return err
	}
	if err := h.restore(ctx, app, file); err != nil {
		return fmt.Errorf("%w. What was there before is in %s", err, saved)
	}
	fmt.Fprintf(say, "Restored. What was there before is in %s\n", saved)
	return nil
}
