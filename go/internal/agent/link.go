package agent

import (
	"bytes"
	"context"
	"crypto/ed25519"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"strconv"
	"time"

	"github.com/cloudcopolit/ai-cloud-deployment-platform/go/internal/web"
)

const (
	mostAnswer    = 8 << 20
	sourceTimeout = 15 * time.Minute
)

// Link calls CloudPilot. Every request goes out from here; nothing connects to this server.
type Link struct {
	id      *Identity
	version string
	http    *http.Client
	now     func() time.Time
}

// NewLink speaks for one identity.
func NewLink(id *Identity, version string) *Link {
	return &Link{id: id, version: version, http: web.Client(30 * time.Second), now: time.Now}
}

// Refused is an answer of CloudPilot that says no.
type Refused struct {
	Status  int
	Message string
}

func (r *Refused) Error() string { return r.Message }

func (l *Link) request(ctx context.Context, method, path string, body any) (*http.Request, error) {
	var payload []byte
	if body != nil {
		var err error
		if payload, err = json.Marshal(body); err != nil {
			return nil, err
		}
	}
	req, err := http.NewRequestWithContext(ctx, method, l.id.API+path, bytes.NewReader(payload))
	if err != nil {
		return nil, err
	}
	at := strconv.FormatInt(l.now().Unix(), 10)
	sum := sha256.Sum256(payload)
	text := method + "\n" + path + "\n" + at + "\n" + hex.EncodeToString(sum[:])
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("User-Agent", "cloudpilot-agent/"+l.version)
	req.Header.Set("X-CloudPilot-Server", l.id.ServerID)
	req.Header.Set("X-CloudPilot-Time", at)
	req.Header.Set("X-CloudPilot-Signature", base64.StdEncoding.EncodeToString(ed25519.Sign(l.id.signer(), []byte(text))))
	return req, nil
}

func (l *Link) call(ctx context.Context, method, path string, body, out any) error {
	req, err := l.request(ctx, method, path, body)
	if err != nil {
		return err
	}
	res, err := l.http.Do(req)
	if err != nil {
		return err
	}
	defer res.Body.Close()
	raw, err := io.ReadAll(io.LimitReader(res.Body, mostAnswer))
	if err != nil {
		return err
	}
	if res.StatusCode >= 300 {
		return refusal(res.StatusCode, raw)
	}
	if out == nil {
		return nil
	}
	return json.Unmarshal(raw, out)
}

func refusal(status int, raw []byte) error {
	var envelope struct {
		Error struct{ Message string }
	}
	if json.Unmarshal(raw, &envelope) != nil || envelope.Error.Message == "" {
		envelope.Error.Message = fmt.Sprintf("CloudPilot answered with HTTP %d", status)
	}
	return &Refused{Status: status, Message: envelope.Error.Message}
}

// join trades the one-time key for a place at CloudPilot and fills in the identity.
func (l *Link) join(ctx context.Context, token string, facts Facts) error {
	public, sealing, err := l.id.publicKeys()
	if err != nil {
		return err
	}
	var joined struct {
		ServerID   string `json:"server_id"`
		Name       string `json:"name"`
		SigningKey []byte `json:"signing_key"`
	}
	err = l.call(ctx, http.MethodPost, "/agent/v1/join", map[string]any{
		"token": token, "public_key": public, "sealing_key": sealing, "version": l.version, "facts": facts,
	}, &joined)
	if err != nil {
		return err
	}
	l.id.ServerID, l.id.Name, l.id.CloudPilot = joined.ServerID, joined.Name, joined.SigningKey
	return nil
}

type published struct {
	Version string `json:"version"`
	Folder  string `json:"folder"`
}

// published asks which agent is the newest and where it is. Its signature decides, not this answer.
func (l *Link) published(ctx context.Context) (published, error) {
	var answer published
	return answer, l.call(ctx, http.MethodGet, "/agent/v1/program", nil, &answer)
}

type next struct {
	Handover  *Handover  `json:"handover"`
	Order     *Signed    `json:"order"`
	Questions []Question `json:"questions"`
	Seconds   int        `json:"seconds"`
}

// work says that the server is there and asks what to do. Facts and state are nil when
// there is nothing new.
func (l *Link) work(ctx context.Context, facts *Facts, state *State) (next, error) {
	var answer next
	greeting := map[string]any{"version": l.version, "trusts": l.id.trusts()}
	if facts != nil {
		greeting["facts"] = facts
	}
	if state != nil {
		greeting["state"] = state
	}
	return answer, l.call(ctx, http.MethodPost, "/agent/v1/work", greeting, &answer)
}

// StepReport is one line of the page people watch.
type StepReport struct {
	Step    string   `json:"step"`
	Status  string   `json:"status"`
	Message string   `json:"message,omitempty"`
	Log     []string `json:"log,omitempty"`
}

// report tells about an order. While one is carried out nobody asks for work, so questions come
// back here.
func (l *Link) report(ctx context.Context, order string, steps ...StepReport) ([]Question, error) {
	var asked struct {
		Questions []Question `json:"questions"`
	}
	body := map[string]any{"steps": append([]StepReport{}, steps...)}
	err := l.call(ctx, http.MethodPost, "/agent/v1/work/"+order+"/report", body, &asked)
	return asked.Questions, err
}

func (l *Link) answer(ctx context.Context, question string, answer Answer) error {
	return l.call(ctx, http.MethodPost, "/agent/v1/questions/"+question+"/answer", answer, nil)
}

// Thing is something that exists on this server now.
type Thing struct {
	Type string `json:"type"`
	Name string `json:"name"`
	ID   string `json:"id,omitempty"`
}

// Outcome ends an order.
type Outcome struct {
	OK        bool     `json:"ok"`
	Code      string   `json:"code,omitempty"`
	Message   string   `json:"message,omitempty"`
	Resources []Thing  `json:"resources,omitempty"`
	Remaining []string `json:"remaining,omitempty"`
	Kept      []string `json:"kept,omitempty"`
}

func (l *Link) finish(ctx context.Context, order string, outcome Outcome) error {
	return l.call(ctx, http.MethodPost, "/agent/v1/work/"+order+"/outcome", outcome, nil)
}

// source opens the archive of an order's plan. The caller compares its fingerprint.
func (l *Link) source(ctx context.Context, order string) (io.ReadCloser, error) {
	req, err := l.request(ctx, http.MethodGet, "/agent/v1/work/"+order+"/source", nil)
	if err != nil {
		return nil, err
	}
	res, err := web.Client(sourceTimeout).Do(req)
	if err != nil {
		return nil, err
	}
	if res.StatusCode != http.StatusOK {
		defer res.Body.Close()
		raw, _ := io.ReadAll(io.LimitReader(res.Body, mostAnswer))
		return nil, refusal(res.StatusCode, raw)
	}
	return res.Body, nil
}
