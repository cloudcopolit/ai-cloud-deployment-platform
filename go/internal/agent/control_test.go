package agent

import (
	"crypto/ecdsa"
	"crypto/ed25519"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/sha256"
	"crypto/sha512"
	"crypto/x509"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
	"time"
)

// control is a small CloudPilot: it lets a server join, hands out orders it signs, serves the
// source and remembers what it was told. It checks every signature.
type control struct {
	t   *testing.T
	key *ecdsa.PrivateKey
	url string
	id  string // of the server

	mu       sync.Mutex
	server   ed25519.PublicKey
	sealing  string
	facts    []Facts
	queue    []string
	source   []byte
	steps    []StepReport
	alive    int
	outcomes []Outcome
	broken   int // how many calls fail first
	answers  chan Answer
	program  published
	files    map[string][]byte // what anybody may download
	handover *Handover         // for servers that trust the key before
}

func newControl(t *testing.T) *control {
	key, err := ecdsa.GenerateKey(elliptic.P384(), rand.Reader)
	if err != nil {
		t.Fatal(err)
	}
	c := &control{t: t, id: "s", key: key, answers: make(chan Answer, 8)}
	server := httptest.NewServer(c)
	t.Cleanup(server.Close)
	c.url = server.URL
	return c
}

func (c *control) sign(about, text string) string {
	sum := sha512.Sum384([]byte(about + "\n" + text))
	mark, err := ecdsa.SignASN1(rand.Reader, c.key, sum[:])
	if err != nil {
		c.t.Fatal(err)
	}
	return encode(mark)
}

func (c *control) public() []byte {
	raw, err := x509.MarshalPKIXPublicKey(c.key.Public())
	if err != nil {
		c.t.Fatal(err)
	}
	return raw
}

func (c *control) trusted() string { return (&Identity{CloudPilot: c.public()}).trusts() }

func (c *control) signed(body string) Signed {
	return Signed{Body: body, Signatures: map[string]string{c.trusted(): c.sign(aboutOrder, body)}}
}

// change gives CloudPilot another key; servers hear of it with their next question.
func (c *control) change() {
	c.mu.Lock()
	defer c.mu.Unlock()
	next := newControl(c.t)
	c.handover = &Handover{PublicKey: next.public(), Signature: c.sign(aboutHandover, encode(next.public()))}
	c.key = next.key
}

func (c *control) identity() *Identity {
	id, err := NewIdentity(c.url)
	if err != nil {
		c.t.Fatal(err)
	}
	id.ServerID, id.Name, id.CloudPilot = c.id, "vps", c.public()
	c.server = id.signer().Public().(ed25519.PublicKey)
	return id
}

func (c *control) order(content map[string]any) {
	raw := make([]byte, 8)
	_, _ = rand.Read(raw)
	content["id"], content["server_id"] = hex.EncodeToString(raw), c.id
	content["expires_at"] = time.Now().Add(time.Hour).Unix()
	body, err := json.Marshal(content)
	if err != nil {
		c.t.Fatal(err)
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	c.queue = append(c.queue, string(body))
}

func (c *control) deploy(p *Plan) {
	text, err := json.Marshal(p)
	if err != nil {
		c.t.Fatal(err)
	}
	sum := sha256.Sum256(text)
	c.order(map[string]any{"kind": "DEPLOY", "plan": string(text), "plan_hash": hex.EncodeToString(sum[:]), "seal_context": "env"})
}

func (c *control) last() (Outcome, []StepReport) {
	c.mu.Lock()
	defer c.mu.Unlock()
	if len(c.outcomes) == 0 {
		c.t.Fatalf("no outcome; steps: %+v", c.steps)
	}
	outcome, steps := c.outcomes[len(c.outcomes)-1], c.steps
	c.steps = nil
	return outcome, steps
}

func (c *control) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	c.mu.Lock()
	defer c.mu.Unlock()
	body, _ := io.ReadAll(r.Body)
	if c.broken > 0 {
		c.broken--
		w.WriteHeader(http.StatusBadGateway)
		return
	}
	var said struct {
		Token      string `json:"token"`
		PublicKey  string `json:"public_key"`
		SealingKey string `json:"sealing_key"`
		Trusts     string `json:"trusts"`
		Facts      *Facts
		Steps      []StepReport
	}
	_ = json.Unmarshal(body, &said)
	if file, there := c.files[r.URL.Path]; there {
		_, _ = w.Write(file)
		return
	}
	if r.URL.Path == "/agent/v1/join" {
		if said.Token != "cps_good" {
			w.WriteHeader(http.StatusNotFound)
			_, _ = io.WriteString(w, `{"error":{"message":"This install command is used or too old."}}`)
			return
		}
		c.server, _ = base64.StdEncoding.DecodeString(said.PublicKey)
		c.sealing = said.SealingKey
		_ = json.NewEncoder(w).Encode(map[string]any{"server_id": "s", "name": "vps", "signing_key": c.public()})
		return
	}
	sum := sha256.Sum256(body)
	text := r.Method + "\n" + r.URL.RequestURI() + "\n" + r.Header.Get("X-CloudPilot-Time") + "\n" + hex.EncodeToString(sum[:])
	signature, _ := base64.StdEncoding.DecodeString(r.Header.Get("X-CloudPilot-Signature"))
	if r.Header.Get("X-CloudPilot-Server") != c.id || !ed25519.Verify(c.server, []byte(text), signature) {
		w.WriteHeader(http.StatusUnauthorized)
		return
	}
	switch {
	case r.URL.Path == "/agent/v1/work":
		if said.Facts != nil {
			c.facts = append(c.facts, *said.Facts)
		}
		answer := map[string]any{"seconds": 0}
		if c.handover != nil && said.Trusts != c.trusted() {
			answer["handover"] = c.handover
		}
		if len(c.queue) > 0 {
			answer["order"] = c.signed(c.queue[0])
			c.queue = c.queue[1:]
		}
		_ = json.NewEncoder(w).Encode(answer)
	case r.URL.Path == "/agent/v1/program":
		_ = json.NewEncoder(w).Encode(c.program)
	case strings.HasSuffix(r.URL.Path, "/source"):
		_, _ = w.Write(c.source)
	case strings.HasSuffix(r.URL.Path, "/answer"):
		var answer Answer
		if err := json.Unmarshal(body, &answer); err != nil {
			c.t.Error(err)
		}
		c.answers <- answer
	case strings.HasSuffix(r.URL.Path, "/report"):
		c.steps = append(c.steps, said.Steps...)
		if len(said.Steps) == 0 {
			c.alive++
		}
		_ = json.NewEncoder(w).Encode(map[string]any{"questions": []any{}})
	case strings.HasSuffix(r.URL.Path, "/outcome"):
		var outcome Outcome
		if err := json.Unmarshal(body, &outcome); err != nil {
			c.t.Error(err)
		}
		c.outcomes = append(c.outcomes, outcome)
		w.WriteHeader(http.StatusNoContent)
	default:
		w.WriteHeader(http.StatusNotFound)
	}
}
