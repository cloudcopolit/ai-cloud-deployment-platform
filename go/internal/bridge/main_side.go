package bridge

import (
	"context"
	"crypto/tls"
	"errors"
	"fmt"
	"io"
	"log/slog"
	"net"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"sync"
	"time"
)

// parked is a connection from another server that waits for a visitor.
type parked struct {
	conn    *line
	slot    slot
	mu      sync.Mutex // about what is written
	taken   bool
	started chan struct{} // its copy is there and listens
	dead    chan struct{}
}

// hub is the main server's side.
type hub struct {
	folder Folder
	log    *slog.Logger

	mu      sync.Mutex
	config  Config
	shows   *tls.Config
	callers map[*line]Peer // who is connected now
	waiting map[slot][]*parked
	came    chan struct{} // closed and replaced when a connection was parked
	open    map[door]net.Listener
	alone   map[door]time.Time // since when nobody waits behind a port
	told    map[string]int
}

// door is an entrance for visitors, or the one next to it that leads to the next release.
type door struct {
	Entrance
	next bool
}

func (d door) port() int {
	if d.next {
		return d.Port + NextDoor
	}
	return d.Port
}

func (d door) slot(c Config) slot {
	if d.next {
		return slot{d.Peer, c.Next, d.Service}
	}
	return slot{d.Peer, c.Serving, d.Service}
}

// between two connections of a busy server there may be none for a moment
const patience = 3 * time.Second

// a copy that is there takes a visitor sooner than this
const soon = time.Second

var safeName = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9._-]{0,200}$`)

func (h *hub) settings() Config {
	h.mu.Lock()
	defer h.mu.Unlock()
	return h.config
}

// call answers one connection of another server.
func (h *hub) call(ctx context.Context, conn *tls.Conn) {
	keep := false
	defer func() {
		if !keep {
			_ = conn.Close()
		}
	}()
	_ = conn.SetDeadline(time.Now().Add(handshake))
	if err := conn.HandshakeContext(ctx); err != nil {
		h.log.Warn("a caller was refused", "from", conn.RemoteAddr().String(), "error", err)
		return
	}
	peer, err := callerOf(conn.ConnectionState(), h.settings().Peers)
	if err != nil {
		h.log.Warn("a caller was refused", "from", conn.RemoteAddr().String(), "error", err)
		return
	}
	l := newLine(conn)
	h.mu.Lock()
	h.callers[l] = peer
	h.mu.Unlock()
	defer func() {
		if !keep {
			h.forget(l)
		}
	}()
	var asked ask
	if err := l.receive(&asked); err != nil {
		return
	}
	switch asked.Want {
	case "serve":
		if l.send(reply{}) == nil {
			keep = true
			h.park(&parked{
				conn: l, slot: slot{peer.ID, asked.Release, asked.Name},
				started: make(chan struct{}), dead: make(chan struct{}),
			})
		}
	case "store":
		h.toStore(ctx, l, asked.Name)
	default:
		if err := h.answer(l, peer, asked); err != nil {
			_ = l.send(reply{Error: err.Error()})
		}
	}
}

func (h *hub) answer(l *line, peer Peer, asked ask) error {
	if !safeName.MatchString(asked.Release) {
		return errors.New("which release?")
	}
	switch asked.Want {
	case "offer":
		offer := Offer{State: Wait}
		if err := read(h.folder.Offer(asked.Release), &offer); err != nil && !errors.Is(err, os.ErrNotExist) {
			return errors.New("the release cannot be read here")
		}
		return l.send(reply{Offer: &offer})
	case "say":
		if asked.Word == nil {
			return errors.New("say what?")
		}
		if err := write(h.folder.Word(asked.Release, peer.ID), asked.Word); err != nil {
			return errors.New("that could not be written down")
		}
		return l.send(reply{})
	case "image":
		return h.sendImage(l, asked)
	default:
		return errors.New("this bridge is too old for that; update the agent")
	}
}

func (h *hub) sendImage(l *line, asked ask) error {
	var offer Offer
	if err := read(h.folder.Offer(asked.Release), &offer); err != nil {
		return errors.New("there is no such release")
	}
	// only a file that the agent named, never a path that a caller made up
	if !safeName.MatchString(asked.Name) || !slices.ContainsFunc(offer.Images, func(i Image) bool { return i.File == asked.Name }) {
		return errors.New("there is no such image")
	}
	file, err := os.Open(h.folder.Image(filepath.Base(asked.Name)))
	if err != nil {
		return errors.New("the image is gone")
	}
	defer file.Close()
	info, err := file.Stat()
	if err != nil {
		return err
	}
	if err := l.send(reply{Size: info.Size()}); err != nil {
		return err
	}
	_ = l.SetDeadline(time.Now().Add(time.Hour))
	_, err = io.Copy(l, file)
	return err
}

// toStore leads a copy to the database or the cache, and to nothing else of this server.
func (h *hub) toStore(ctx context.Context, l *line, name string) {
	address, known := h.settings().Stores[name]
	if !known {
		_ = l.send(reply{Error: "this environment has no " + limited(name)})
		_ = l.Close()
		return
	}
	dialer := net.Dialer{Timeout: handshake}
	store, err := dialer.DialContext(ctx, "tcp", address)
	if err != nil {
		_ = l.send(reply{Error: "the " + limited(name) + " does not answer"})
		_ = l.Close()
		return
	}
	if l.send(reply{}) != nil {
		_ = l.Close()
		_ = store.Close()
		return
	}
	_ = l.SetDeadline(time.Time{})
	join(l, store)
}

func limited(text string) string { return text[:min(len(text), 40)] }

// ───────────────────────── visitors ─────────────────────────

func (h *hub) park(p *parked) {
	_ = p.conn.SetDeadline(time.Time{})
	h.mu.Lock()
	h.waiting[p.slot] = append(h.waiting[p.slot], p)
	close(h.came)
	h.came = make(chan struct{})
	h.mu.Unlock()
	go h.listenTo(p)
}

// listenTo hears the signs of life of a parked connection, until its copy begins to talk.
func (h *hub) listenTo(p *parked) {
	for {
		_ = p.conn.SetReadDeadline(time.Now().Add(silence))
		sign, err := p.conn.in.ReadByte()
		if err == nil && sign == 'S' {
			_ = p.conn.SetReadDeadline(time.Time{})
			close(p.started)
			return
		}
		if err == nil {
			err = p.write('.')
		}
		if err != nil {
			h.leave(p)
			close(p.dead)
			_ = p.conn.Close()
			h.forget(p.conn)
			return
		}
	}
}

func (h *hub) forget(l *line) {
	h.mu.Lock()
	defer h.mu.Unlock()
	delete(h.callers, l)
}

// write answers a sign of life, unless a visitor has the connection already.
func (p *parked) write(sign byte) error {
	p.mu.Lock()
	defer p.mu.Unlock()
	if p.taken {
		return nil
	}
	p.taken = sign == 'G'
	_ = p.conn.SetWriteDeadline(time.Now().Add(handshake))
	_, err := p.conn.Write([]byte{sign})
	_ = p.conn.SetWriteDeadline(time.Time{})
	return err
}

func (h *hub) leave(p *parked) {
	h.mu.Lock()
	defer h.mu.Unlock()
	h.waiting[p.slot] = slices.DeleteFunc(h.waiting[p.slot], func(other *parked) bool { return other == p })
	if len(h.waiting[p.slot]) == 0 {
		delete(h.waiting, p.slot)
	}
}

// next is a connection that waits, or one that comes soon.
func (h *hub) next(ctx context.Context, wanted slot) *parked {
	for {
		h.mu.Lock()
		if all := h.waiting[wanted]; len(all) > 0 {
			p := all[len(all)-1] // the newest: the most likely to be alive
			h.waiting[wanted] = all[:len(all)-1]
			h.mu.Unlock()
			return p
		}
		came := h.came
		h.mu.Unlock()
		select {
		case <-ctx.Done():
			return nil
		case <-came:
		}
	}
}

// lead brings one visitor to a copy on another server. Nothing of what the visitor sends is
// read before a copy answered, so another connection can be tried without harm.
func (h *hub) lead(ctx context.Context, visitor net.Conn, wanted slot) {
	ctx, stop := context.WithTimeout(ctx, 3*soon)
	defer stop()
	for {
		p := h.next(ctx, wanted)
		if p == nil {
			_ = visitor.Close()
			return
		}
		if p.write('G') == nil {
			select {
			case <-p.started:
				join(visitor, p.conn)
				h.forget(p.conn)
				return
			case <-p.dead:
			case <-ctx.Done():
			case <-time.After(soon):
				h.doubt(wanted)
			}
		}
		_ = p.conn.Close()
	}
}

// doubt hangs up on everybody who waits for the same: when one of them is silent, the server is
// probably gone without a word, and one that lives calls again at once.
func (h *hub) doubt(silent slot) {
	h.mu.Lock()
	all := slices.Clone(h.waiting[silent])
	for d := range h.open { // no patience: the port closes unless somebody calls by then
		if d.slot(h.config) == silent {
			h.alone[d] = time.Time{}
		}
	}
	h.mu.Unlock()
	for _, p := range all {
		_ = p.conn.Close()
	}
}

// arrange opens a port for each service on each server that has copies of the release that gets
// visitors, and closes the others: the proxy then sees at once that nobody is there.
func (h *hub) arrange(ctx context.Context) {
	h.mu.Lock()
	defer h.mu.Unlock()
	now := time.Now()
	wanted := map[door]bool{}
	for _, e := range h.config.Entrances {
		for _, d := range []door{{e, false}, {e, true}} {
			if len(h.waiting[d.slot(h.config)]) > 0 {
				delete(h.alone, d)
				wanted[d] = true
			} else if since, known := h.alone[d]; !known {
				h.alone[d] = now
				wanted[d] = h.open[d] != nil
			} else {
				wanted[d] = h.open[d] != nil && now.Sub(since) < patience
			}
		}
	}
	for d, listener := range h.open {
		if !wanted[d] {
			_ = listener.Close()
			delete(h.open, d)
		}
	}
	for d, is := range wanted {
		if !is || h.open[d] != nil {
			continue
		}
		listener, err := net.Listen("tcp", fmt.Sprintf(":%d", d.port()))
		if err != nil {
			h.log.Error("a port could not be opened", "port", d.port(), "error", err)
			continue
		}
		h.open[d] = listener
		go h.welcome(ctx, listener, d)
	}
}

func (h *hub) welcome(ctx context.Context, listener net.Listener, d door) {
	for {
		visitor, err := listener.Accept()
		if err != nil {
			return
		}
		// the release may be another one than when the port was opened
		go h.lead(ctx, visitor, d.slot(h.settings()))
	}
}

func (h *hub) count() map[string]int {
	h.mu.Lock()
	defer h.mu.Unlock()
	state := map[string]int{}
	for s, all := range h.waiting {
		state[s.String()] = len(all)
	}
	return state
}

func (h *hub) run(ctx context.Context, listener net.Listener) error {
	defer listener.Close()
	go func() {
		<-ctx.Done()
		_ = listener.Close()
	}()
	for {
		conn, err := listener.Accept()
		if err != nil {
			if ctx.Err() != nil {
				return nil
			}
			return fmt.Errorf("the bridge can take no more calls: %w", err)
		}
		tuned(conn)
		h.mu.Lock()
		shows := h.shows
		h.mu.Unlock()
		go h.call(ctx, tls.Server(conn, shows))
	}
}
