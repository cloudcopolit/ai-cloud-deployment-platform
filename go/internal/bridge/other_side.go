package bridge

import (
	"context"
	"crypto/tls"
	"errors"
	"fmt"
	"io"
	"log/slog"
	"maps"
	"net"
	"sync"
	"sync/atomic"
	"time"
)

const (
	fewestReady = 4 // connections that wait for visitors, for each service
	mostReady   = 64
)

// Caller is another server's way to the main one.
type Caller struct{ folder Folder }

// Caller speaks with the keys and to the server of this folder.
func (f Folder) Caller() Caller { return Caller{f} }

func (c Caller) dial(ctx context.Context, first ask) (*line, reply, error) {
	config, err := c.folder.Configured()
	if err != nil {
		return nil, reply{}, err
	}
	way, err := c.folder.calling(config)
	if err != nil {
		return nil, reply{}, err
	}
	ctx, stop := context.WithTimeout(ctx, handshake)
	defer stop()
	plain, err := (&net.Dialer{}).DialContext(ctx, "tcp", config.Address)
	if err != nil {
		return nil, reply{}, fmt.Errorf("%s does not answer at %s: is this port open for this server?", config.Main.Name, config.Address)
	}
	tuned(plain)
	conn := tls.Client(plain, way)
	_ = conn.SetDeadline(time.Now().Add(handshake))
	l := newLine(conn)
	var answer reply
	err = conn.HandshakeContext(ctx)
	if err == nil {
		err = errors.Join(l.send(first), l.receive(&answer))
	}
	if err != nil {
		_ = conn.Close()
		return nil, reply{}, fmt.Errorf("%s at %s did not let this server in: %w", config.Main.Name, config.Address, err)
	}
	if answer.Error != "" {
		_ = conn.Close()
		return nil, reply{}, errors.New(answer.Error)
	}
	_ = conn.SetDeadline(time.Time{})
	return l, answer, nil
}

// Offer asks what the main server has for a release.
func (c Caller) Offer(ctx context.Context, release string) (Offer, error) {
	l, answer, err := c.dial(ctx, ask{Want: "offer", Release: release})
	if err != nil {
		return Offer{}, err
	}
	defer l.Close()
	if answer.Offer == nil {
		return Offer{}, errors.New("the main server did not answer the question")
	}
	return *answer.Offer, nil
}

// Say tells the main server how a release does here.
func (c Caller) Say(ctx context.Context, release string, word Word) error {
	l, _, err := c.dial(ctx, ask{Want: "say", Release: release, Word: &word})
	if err != nil {
		return err
	}
	return l.Close()
}

// Image opens one image of a release.
func (c Caller) Image(ctx context.Context, release, file string) (io.ReadCloser, error) {
	l, answer, err := c.dial(ctx, ask{Want: "image", Release: release, Name: file})
	if err != nil {
		return nil, err
	}
	stop := context.AfterFunc(ctx, func() { _ = l.Close() })
	return &whole{Reader: io.LimitReader(l, answer.Size), left: answer.Size, close: func() error { stop(); return l.Close() }}, nil
}

// whole says so when a file ends before its end.
type whole struct {
	io.Reader
	left  int64
	close func() error
}

func (w *whole) Read(p []byte) (int, error) {
	n, err := w.Reader.Read(p)
	w.left -= int64(n)
	if errors.Is(err, io.EOF) && w.left > 0 {
		err = io.ErrUnexpectedEOF
	}
	return n, err
}

func (w *whole) Close() error { return w.close() }

// ───────────────────────── what stays open ─────────────────────────

// spoke is the side of another server: it keeps connections ready for visitors, and leads the
// copies here to the data stores there.
type spoke struct {
	caller Caller
	log    *slog.Logger

	mu     sync.Mutex
	ready  map[Copy]*ready
	stores map[string]net.Listener
}

// ready keeps enough connections waiting for one service.
type ready struct {
	stop    context.CancelFunc
	waiting atomic.Int64
	busy    atomic.Int64
	more    chan struct{}
}

func (s *spoke) arrange(ctx context.Context, c Config) {
	s.mu.Lock()
	defer s.mu.Unlock()
	wanted := map[Copy]bool{}
	for _, one := range c.Copies {
		wanted[one] = true
		if s.ready[one] == nil {
			own, stop := context.WithCancel(ctx)
			r := &ready{stop: stop, more: make(chan struct{}, 1)}
			s.ready[one] = r
			go s.keep(own, one, r)
		}
	}
	for one, r := range s.ready {
		if !wanted[one] {
			r.stop()
			delete(s.ready, one)
		}
	}
	for name, address := range c.Listen {
		if s.stores[name] != nil {
			continue
		}
		listener, err := net.Listen("tcp", address)
		if err != nil {
			s.log.Error("a port could not be opened", "address", address, "error", err)
			continue
		}
		s.stores[name] = listener
		go s.store(ctx, listener, name)
	}
	for name, listener := range maps.Clone(s.stores) {
		if _, ok := c.Listen[name]; !ok {
			_ = listener.Close()
			delete(s.stores, name)
		}
	}
}

func (s *spoke) store(ctx context.Context, listener net.Listener, name string) {
	for {
		conn, err := listener.Accept()
		if err != nil {
			return
		}
		go func() {
			l, _, err := s.caller.dial(ctx, ask{Want: "store", Name: name})
			if err != nil {
				s.log.Warn("no way to the store", "store", name, "error", err)
				_ = conn.Close()
				return
			}
			join(conn, l)
		}()
	}
}

// keep dials as many as wait too few, and more while there are many visitors.
func (s *spoke) keep(ctx context.Context, one Copy, r *ready) {
	pause := time.Duration(0)
	var failed atomic.Bool
	for ctx.Err() == nil {
		enough := min(max(fewestReady, r.busy.Load()/2), mostReady)
		for r.waiting.Load() < enough {
			r.waiting.Add(1)
			go func() {
				failed.Store(s.wait(ctx, one, r) != nil)
			}()
		}
		if failed.Load() { // the main server is away: ask less and less often
			pause = min(max(2*pause, time.Second), 15*time.Second)
		} else {
			pause = 0
		}
		timer := time.NewTimer(max(pause, beat))
		more := r.more
		if pause > 0 {
			more = nil
		}
		select {
		case <-ctx.Done():
		case <-more:
		case <-timer.C:
		}
		timer.Stop()
	}
}

func (r *ready) wake() {
	select {
	case r.more <- struct{}{}:
	default:
	}
}

// wait keeps one connection until a visitor comes, and then carries that visitor.
func (s *spoke) wait(ctx context.Context, one Copy, r *ready) error {
	var once sync.Once
	leave := func() { once.Do(func() { r.waiting.Add(-1); r.wake() }) }
	defer leave()
	l, _, err := s.caller.dial(ctx, ask{Want: "serve", Release: one.Release, Name: one.Service})
	if err != nil {
		if ctx.Err() == nil {
			s.log.Warn("no way to the main server", "service", one.Service, "error", err)
		}
		return err
	}
	stop := context.AfterFunc(ctx, func() { _ = l.Close() }) // while it waits, not after that
	defer stop()
	for {
		// a sign of life, and its answer or a visitor
		_ = l.SetDeadline(time.Now().Add(silence))
		if _, err := l.Write([]byte{'.'}); err != nil {
			_ = l.Close()
			return nil // it was there: call again
		}
		sign, err := l.sign(time.Now().Add(beat))
		if err != nil {
			_ = l.Close()
			return nil
		}
		if sign == 'G' {
			break
		}
	}
	stop()
	leave()
	r.busy.Add(1)
	defer r.busy.Add(-1)
	copyHere, err := (&net.Dialer{Timeout: beat}).DialContext(ctx, "tcp", one.Address)
	if err != nil {
		_ = l.Close() // the main server tries another one
		return nil
	}
	_ = l.SetDeadline(time.Time{})
	if _, err := l.Write([]byte{'S'}); err != nil {
		_ = l.Close()
		_ = copyHere.Close()
		return nil
	}
	join(copyHere, l)
	return nil
}

// sign reads the answers to signs of life until the time for the next one, or until a visitor.
func (l *line) sign(until time.Time) (byte, error) {
	answered := false
	for {
		deadline := until
		if !answered {
			deadline = time.Now().Add(silence)
		}
		_ = l.SetReadDeadline(deadline)
		sign, err := l.in.ReadByte()
		var slow net.Error
		if errors.As(err, &slow) && slow.Timeout() && answered {
			return '.', nil
		}
		if err != nil || sign == 'G' {
			return sign, err
		}
		answered = true
	}
}
