package agent

import (
	"compress/gzip"
	"context"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strings"
	"time"
)

const (
	backupEvery = 24 * time.Hour
	stamp       = "20060102T150405Z"
	finalMark   = "final"
)

// backup saves the database of an environment to a file on this server and returns its path.
// Half a backup never gets the name of a whole one.
func (h *Host) backup(ctx context.Context, app, why string) (string, error) {
	state, err := h.loadApp(app)
	if err != nil {
		return "", err
	}
	kind, known := engines[state.Engine]
	if !known {
		return "", errors.New("this environment has no database")
	}
	folder := h.backups(app)
	if err := os.MkdirAll(folder, 0o700); err != nil {
		return "", err
	}
	draft, err := os.CreateTemp(folder, ".draft-*")
	if err != nil {
		return "", err
	}
	defer os.Remove(draft.Name())
	compressed := gzip.NewWriter(draft)
	err = h.inDatabase(ctx, app, nil, compressed, kind.dump)
	if err = errors.Join(err, compressed.Close(), draft.Sync(), draft.Close()); err != nil {
		return "", err
	}
	file := filepath.Join(folder, h.now().UTC().Format(stamp)+"-"+why+kind.suffix+".gz")
	if err := os.Rename(draft.Name(), file); err != nil {
		return "", err
	}
	state.LastBackup = h.now().UTC()
	return file, h.saveApp(app, state)
}

// restore replaces the content of the database with a backup. Only a person on this server can
// ask for it.
func (h *Host) restore(ctx context.Context, app, file string) error {
	state, err := h.loadApp(app)
	if err != nil {
		return err
	}
	kind, known := engines[state.Engine]
	if !known {
		return errors.New("this environment has no database")
	}
	if !strings.HasSuffix(file, kind.suffix+".gz") {
		return fmt.Errorf("%s is not a backup of a %s database", file, state.Engine)
	}
	archive, err := os.Open(file)
	if err != nil {
		return err
	}
	defer archive.Close()
	content, err := gzip.NewReader(archive)
	if err != nil {
		return err
	}
	return h.inDatabase(ctx, app, content, io.Discard, kind.restore)
}

// apps lists the environments of this server.
func (h *Host) apps() []string {
	folders, _ := os.ReadDir(h.path("apps"))
	var found []string
	for _, folder := range folders {
		if appName.MatchString(folder.Name()) {
			found = append(found, folder.Name())
		}
	}
	return found
}

// dailyBackups saves every database that asks for it once a day and removes what is older than
// its environment wants to keep. It returns what went wrong, by environment.
func (h *Host) dailyBackups(ctx context.Context) map[string]error {
	problems := map[string]error{}
	for _, app := range h.apps() {
		state, err := h.loadApp(app)
		if err != nil || state.Engine == "" || state.BackupDays == 0 {
			continue
		}
		if h.now().Sub(state.LastBackup) < backupEvery {
			continue
		}
		if _, err := h.backup(ctx, app, "daily"); err != nil {
			problems[app] = err
			continue // old backups stay while there is no new one
		}
		h.forgetBackups(app, state.BackupDays)
	}
	return problems
}

func (h *Host) forgetBackups(app string, days int) {
	oldest := h.now().UTC().Add(-time.Duration(days) * 24 * time.Hour)
	files, _ := os.ReadDir(h.backups(app))
	for _, file := range files {
		at, rest, _ := strings.Cut(file.Name(), "-")
		made, err := time.Parse(stamp, at)
		if err == nil && made.Before(oldest) && !strings.HasPrefix(rest, finalMark) {
			_ = os.Remove(filepath.Join(h.backups(app), file.Name()))
		}
	}
}
