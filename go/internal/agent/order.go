package agent

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"time"
)

// Order is one piece of work, as CloudPilot signed it.
type Order struct {
	ID        string `json:"id"`
	ServerID  string `json:"server_id"`
	Kind      string `json:"kind"` // DEPLOY or DESTROY
	ExpiresAt int64  `json:"expires_at"`

	// to deploy: the plan as text, because its fingerprint is of exactly these characters
	PlanText    string `json:"plan"`
	PlanHash    string `json:"plan_hash"`
	SealContext string `json:"seal_context"`
	Plan        *Plan  `json:"-"`

	// to destroy
	App         string `json:"app"`
	FinalBackup bool   `json:"final_backup"`
}

// Signed is an order on its way: its text, and signatures by the name of the key.
type Signed struct {
	Body       string            `json:"body"`
	Signatures map[string]string `json:"signatures"`
}

// readOrder believes nothing before the signature: not from CloudPilot's deploy runner, not for
// this server, too old, already done, or a plan that is not the approved one are all refused.
func readOrder(id *Identity, sent Signed, now time.Time, done func(string) bool) (*Order, error) {
	if !id.signed(aboutOrder, sent.Body, sent.Signatures[id.trusts()]) {
		return nil, errors.New("the order is not signed by CloudPilot")
	}
	var order Order
	if err := json.Unmarshal([]byte(sent.Body), &order); err != nil {
		return nil, fmt.Errorf("the order cannot be read: %w", err)
	}
	switch {
	case order.ServerID != id.ServerID:
		return nil, errors.New("the order is for another server")
	case now.Unix() > order.ExpiresAt:
		return nil, errors.New("the order is too old")
	case order.ID == "" || done(order.ID):
		return nil, errors.New("the order was carried out already")
	}
	switch order.Kind {
	case "DEPLOY":
		if err := order.readPlan(); err != nil {
			return &order, err
		}
		if !order.Plan.has(id.ServerID) {
			return &order, errors.New("the plan does not name this server")
		}
		return &order, nil
	case "DESTROY":
		if !appName.MatchString(order.App) {
			return nil, errors.New("the order names no environment")
		}
		return &order, nil
	default:
		return nil, fmt.Errorf("this agent does not know the order %q; update it", order.Kind)
	}
}

func (o *Order) readPlan() error {
	sum := sha256.Sum256([]byte(o.PlanText))
	if hex.EncodeToString(sum[:]) != o.PlanHash {
		return errors.New("the plan is not the one that was approved")
	}
	o.Plan = &Plan{}
	if err := json.Unmarshal([]byte(o.PlanText), o.Plan); err != nil {
		return fmt.Errorf("the plan cannot be read: %w", err)
	}
	return o.Plan.Validate()
}
