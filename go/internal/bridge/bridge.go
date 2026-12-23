// Package bridge joins the servers of one environment. One of them, the main server, has the
// address, the database and the cache; the others run more copies of the same services. A small
// program next to them carries three things between them, encrypted, and nothing else: visitors
// from the main server to the copies, connections of the copies to the data stores, and what a
// new release needs.
//
// The others always call the main server, so only that one needs a port that they can reach.
// Both sides show a certificate that is signed with the key the server has at CloudPilot, and
// each knows the keys it may talk to from the plan that a person approved.
package bridge

import (
	"bufio"
	"crypto/tls"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"os"
	"path/filepath"
	"sync"
	"time"
)

const (
	// Port is where the main server's bridge listens inside its container.
	Port = 7443

	handshake = 10 * time.Second
	beat      = 5 * time.Second
	silence   = 3 * beat // without a sign of life a connection counts as dead
	mostLine  = 1 << 20
)

// Peer is another server: its number, name and public key at CloudPilot.
type Peer struct {
	ID   string `json:"id"`
	Name string `json:"name"`
	Key  []byte `json:"key"`
}

// Config is what the agent wants from the bridge. It may change at any time.
type Config struct {
	App string `json:"app"`
	// the main server: who may call, whose copies get visitors, and where the stores are
	Peers     []Peer            `json:"peers,omitempty"`
	Entrances []Entrance        `json:"entrances,omitempty"`
	Serving   string            `json:"serving,omitempty"`
	Next      string            `json:"next,omitempty"` // to be tried before it gets visitors
	Stores    map[string]string `json:"stores,omitempty"`
	// another server: whom to call, and what runs here
	Main    *Peer             `json:"main,omitempty"`
	Address string            `json:"address,omitempty"`
	Copies  []Copy            `json:"copies,omitempty"`
	Listen  map[string]string `json:"listen,omitempty"` // store -> where the copies look for it
}

// Entrance is a port on which the proxy of the main server finds the copies of one service on one
// other server. It is open only while there are any.
type Entrance struct {
	Port    int    `json:"port"`
	Peer    string `json:"peer"`
	Service string `json:"service"`
}

// FirstEntrance is the lowest port for an entrance. So many ports above each of them is a door to
// the next release, for the agent alone.
const (
	FirstEntrance = 10000
	NextDoor      = 1000
)

// Copy is a service of a release that runs on this server.
type Copy struct {
	Release string `json:"release"`
	Service string `json:"service"`
	Address string `json:"address"`
}

// Offer is what the main server has for the others: a release that works there. Its state says
// what became of it.
type Offer struct {
	State       string            `json:"state"` // ready, done, gone; wait: nothing yet
	Environment map[string]string `json:"environment,omitempty"`
	Images      []Image           `json:"images,omitempty"`
}

// Image is a file with one image of the release.
type Image struct {
	Name string `json:"name"`
	File string `json:"file"`
}

const (
	Wait  = "wait"
	Ready = "ready"
	Done  = "done"
	Gone  = "gone"
)

// Word is how a release did on one of the other servers.
type Word struct {
	OK      bool   `json:"ok"`
	Message string `json:"message,omitempty"`
}

// Folder is what the agent and the bridge share. Only root reads it: an offer has the values of
// secrets.
type Folder string

func (f Folder) config() string { return filepath.Join(string(f), "config.json") }
func (f Folder) keys() string   { return filepath.Join(string(f), "keys.json") }
func (f Folder) state() string  { return filepath.Join(string(f), "state.json") }
func (f Folder) Offer(release string) string {
	return filepath.Join(string(f), "offers", release+".json")
}
func (f Folder) Image(file string) string { return filepath.Join(string(f), "images", file) }
func (f Folder) Word(release, peer string) string {
	return filepath.Join(string(f), "said", release, peer+".json")
}

// ask is the first line of a connection.
type ask struct {
	Want    string `json:"want"` // offer, image, say, store, serve
	Release string `json:"release,omitempty"`
	Name    string `json:"name,omitempty"` // of a store, a service or an image file
	Word    *Word  `json:"word,omitempty"`
}

type reply struct {
	Error string `json:"error,omitempty"`
	Offer *Offer `json:"offer,omitempty"`
	Size  int64  `json:"size,omitempty"`
}

// line is a connection that is read line by line first and as it is after that.
type line struct {
	*tls.Conn
	in *bufio.Reader
}

func newLine(conn *tls.Conn) *line { return &line{Conn: conn, in: bufio.NewReaderSize(conn, 4096)} }

func (l *line) Read(p []byte) (int, error) { return l.in.Read(p) }

func (l *line) send(value any) error {
	raw, err := json.Marshal(value)
	if err != nil {
		return err
	}
	_, err = l.Write(append(raw, '\n'))
	return err
}

func (l *line) receive(into any) error {
	var raw []byte
	for {
		part, err := l.in.ReadSlice('\n')
		raw = append(raw, part...)
		if err == nil {
			return json.Unmarshal(raw, into)
		}
		if !errors.Is(err, bufio.ErrBufferFull) || len(raw) > mostLine {
			return errors.Join(err, errors.New("no whole line"))
		}
	}
}

type closesWrite interface{ CloseWrite() error }

// join carries bytes both ways until both ends are done.
func join(a, b net.Conn) {
	var both sync.WaitGroup
	carry := func(to, from net.Conn) {
		defer both.Done()
		_, err := io.Copy(to, from)
		if end, ok := to.(closesWrite); ok && err == nil {
			err = end.CloseWrite()
		}
		if err != nil { // one end is broken: the other one has nobody to talk to
			_ = a.Close()
			_ = b.Close()
		}
	}
	both.Add(2)
	go carry(a, b)
	go carry(b, a)
	both.Wait()
	_ = a.Close()
	_ = b.Close()
}

// ───────────────────────── files ─────────────────────────

func read(path string, into any) error {
	raw, err := os.ReadFile(path)
	if err != nil {
		return err
	}
	if err := json.Unmarshal(raw, into); err != nil {
		return fmt.Errorf("%s is damaged: %w", path, err)
	}
	return nil
}

// write replaces a file in one step: whoever reads it sees the old one or the new one.
func write(path string, value any) error {
	raw, err := json.Marshal(value)
	if err != nil {
		return err
	}
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
		return err
	}
	draft, err := os.CreateTemp(filepath.Dir(path), ".draft-*")
	if err != nil {
		return err
	}
	defer os.Remove(draft.Name())
	_, err = draft.Write(raw)
	if err = errors.Join(err, draft.Close()); err != nil {
		return err
	}
	return os.Rename(draft.Name(), path)
}

// Configure tells the bridge what to do from now on.
func (f Folder) Configure(c Config) error { return write(f.config(), c) }

// Configured is what it does now.
func (f Folder) Configured() (Config, error) {
	var c Config
	return c, read(f.config(), &c)
}

// Offers changes what the main server has for the others.
func (f Folder) Offers(release string, offer Offer) error { return write(f.Offer(release), offer) }

// Said is what another server said about a release; nil while it said nothing.
func (f Folder) Said(release, peer string) (*Word, error) {
	var word Word
	if err := read(f.Word(release, peer), &word); err != nil {
		if errors.Is(err, os.ErrNotExist) {
			err = nil
		}
		return nil, err
	}
	return &word, nil
}

// Waiting is how many connections stand ready for the visitors of a service on another server.
func (f Folder) Waiting(peer, release, service string) int {
	state := map[string]int{}
	_ = read(f.state(), &state)
	return state[slot{peer, release, service}.String()]
}

type slot struct{ peer, release, service string }

func (s slot) String() string { return s.peer + "/" + s.release + "/" + s.service }
