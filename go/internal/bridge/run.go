package bridge

import (
	"context"
	"errors"
	"fmt"
	"log/slog"
	"maps"
	"net"
	"os"
	"reflect"
	"slices"
	"time"
)

const lookEvery = 500 * time.Millisecond

// Run is the bridge of one environment on one server, until the context ends. The agent changes
// its files; the bridge looks at them twice a second.
func Run(ctx context.Context, folder Folder, log *slog.Logger) error {
	config, err := folder.Configured()
	if err != nil {
		return err
	}
	if config.Main != nil {
		s := &spoke{caller: folder.Caller(), log: log, ready: map[Copy]*ready{}, stores: map[string]net.Listener{}}
		defer s.arrange(ctx, Config{})
		return follow(ctx, folder, log, func(c Config) error { s.arrange(ctx, c); return nil })
	}
	listener, err := net.Listen("tcp", fmt.Sprintf(":%d", Port))
	if err != nil {
		return err
	}
	return answer(ctx, folder, log, listener)
}

func answer(ctx context.Context, folder Folder, log *slog.Logger, listener net.Listener) error {
	ctx, stop := context.WithCancelCause(ctx)
	defer stop(nil)
	h := &hub{
		folder: folder, log: log, callers: map[*line]Peer{}, waiting: map[slot][]*parked{},
		came: make(chan struct{}), open: map[door]net.Listener{}, alone: map[door]time.Time{},
	}
	defer h.close()
	started := false
	err := follow(ctx, folder, log, func(c Config) error {
		if err := h.adopt(c); err != nil {
			return err
		}
		h.arrange(ctx)
		h.tell()
		if !started {
			started = true
			go func() { stop(h.run(ctx, listener)) }()
		}
		return nil
	})
	if cause := context.Cause(ctx); err == nil && !errors.Is(cause, context.Canceled) {
		err = cause
	}
	return err
}

// follow applies the settings now, and again and again: they may have changed, and so may what
// they are about.
func follow(ctx context.Context, folder Folder, log *slog.Logger, arrange func(Config) error) error {
	var config Config
	var seen os.FileInfo
	for {
		info, err := os.Stat(folder.config())
		if err == nil && (seen == nil || !os.SameFile(seen, info)) {
			var next Config
			if next, err = folder.Configured(); err == nil {
				config, seen = next, info
			}
		}
		if err == nil {
			err = arrange(config)
		}
		if err != nil {
			if seen == nil {
				return err
			}
			log.Error("the bridge goes on as before", "error", err)
		}
		select {
		case <-ctx.Done():
			return nil
		case <-time.After(lookEvery):
		}
	}
}

// adopt takes over new settings, and hangs up on servers that are no longer in them.
func (h *hub) adopt(c Config) error {
	if h.shows != nil && reflect.DeepEqual(c, h.config) {
		return nil
	}
	shows, err := h.folder.answering(c)
	if err != nil {
		return err
	}
	h.mu.Lock()
	defer h.mu.Unlock()
	h.config, h.shows = c, shows
	for l, peer := range h.callers {
		// one that was set up again has another key
		if !slices.ContainsFunc(c.Peers, func(p Peer) bool { return reflect.DeepEqual(p, peer) }) {
			_ = l.Close()
			delete(h.callers, l)
		}
	}
	return nil
}

func (h *hub) close() {
	h.mu.Lock()
	defer h.mu.Unlock()
	for e, listener := range h.open {
		_ = listener.Close()
		delete(h.open, e)
	}
	for l := range h.callers {
		_ = l.Close()
	}
}

// tell writes down how many wait where; the agent wants to know before it leads visitors there.
func (h *hub) tell() {
	if state := h.count(); !maps.Equal(state, h.told) || h.told == nil {
		if err := write(h.folder.state(), state); err == nil {
			h.told = state
		}
	}
}
