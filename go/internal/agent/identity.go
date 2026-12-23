// Package agent runs on a customer's own server. It asks CloudPilot for work, checks that a
// person approved it and that CloudPilot signed it for this server, and turns a description of an
// environment into containers. It cannot be told to run a command of the server itself.
package agent

import (
	"crypto/ecdh"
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
	"errors"
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
)

// Identity is who this server is to CloudPilot. Its two private keys are made here and never
// leave the machine.
type Identity struct {
	API      string `json:"api"`
	ServerID string `json:"server_id"`
	Name     string `json:"name"`
	// signs every request (Ed25519), opens what is sealed for this server (X25519)
	Key     []byte `json:"key"`
	Sealing []byte `json:"sealing"`
	// what orders have to be signed with: a public key as AWS writes it (SubjectPublicKeyInfo)
	CloudPilot []byte `json:"cloudpilot"`
}

// What a signature is about stands in what is signed: one for a key is never one for an order.
const (
	aboutOrder    = "cloudpilot order 1"
	aboutHandover = "cloudpilot key 1"
)

// Handover is the next key of CloudPilot, signed with the one this server trusts now.
type Handover struct {
	PublicKey []byte `json:"public_key"`
	Signature string `json:"signature"`
}

// NewIdentity makes fresh keys.
func NewIdentity(api string) (*Identity, error) {
	_, key, err := ed25519.GenerateKey(rand.Reader)
	if err != nil {
		return nil, err
	}
	sealing, err := ecdh.X25519().GenerateKey(rand.Reader)
	if err != nil {
		return nil, err
	}
	return &Identity{API: api, Key: key.Seed(), Sealing: sealing.Bytes()}, nil
}

func (id *Identity) signer() ed25519.PrivateKey { return ed25519.NewKeyFromSeed(id.Key) }

func (id *Identity) publicKeys() (signing, sealing string, err error) {
	own, err := ecdh.X25519().NewPrivateKey(id.Sealing)
	if err != nil {
		return "", "", err
	}
	public := id.signer().Public().(ed25519.PublicKey)
	encode := base64.StdEncoding.EncodeToString
	return encode(public), encode(own.PublicKey().Bytes()), nil
}

// signed says whether CloudPilot wrote this. No order is believed otherwise.
func (id *Identity) signed(about, text, signature string) bool {
	key, err := keyOf(id.CloudPilot)
	if err != nil {
		return false
	}
	mark, err := base64.StdEncoding.DecodeString(signature)
	sum := sha512.Sum384([]byte(about + "\n" + text))
	return err == nil && ecdsa.VerifyASN1(key, sum[:], mark)
}

// trusts is how CloudPilot calls the key this server obeys: the beginning of its fingerprint.
func (id *Identity) trusts() string {
	sum := sha256.Sum256(id.CloudPilot)
	return hex.EncodeToString(sum[:])[:16]
}

// follow obeys the next key from now on, if the present one says so. The present one is then
// forgotten: whoever stole it can order nothing here any more.
func (id *Identity) follow(next Handover) error {
	if !id.signed(aboutHandover, base64.StdEncoding.EncodeToString(next.PublicKey), next.Signature) {
		return errors.New("the next key is not signed by CloudPilot")
	}
	if _, err := keyOf(next.PublicKey); err != nil {
		return err
	}
	id.CloudPilot = next.PublicKey
	return nil
}

func keyOf(raw []byte) (*ecdsa.PublicKey, error) {
	found, err := x509.ParsePKIXPublicKey(raw)
	if err != nil {
		return nil, fmt.Errorf("the key of CloudPilot cannot be read: %w", err)
	}
	key, ok := found.(*ecdsa.PublicKey)
	if !ok || key.Curve != elliptic.P384() {
		return nil, errors.New("the key of CloudPilot is of another kind; update the agent")
	}
	return key, nil
}

// ErrNotJoined means that nobody connected this server yet.
var ErrNotJoined = errors.New("this server is not connected to CloudPilot; use the command CloudPilot shows under Servers")

// LoadIdentity reads what join wrote.
func LoadIdentity(path string) (*Identity, error) {
	var id Identity
	if err := readJSON(path, &id); err != nil {
		if errors.Is(err, fs.ErrNotExist) {
			return nil, ErrNotJoined
		}
		return nil, err
	}
	if _, err := keyOf(id.CloudPilot); err != nil || len(id.Key) != ed25519.SeedSize || id.ServerID == "" {
		return nil, fmt.Errorf("%s is damaged; connect the server again", path)
	}
	return &id, nil
}

func readJSON(path string, into any) error {
	raw, err := os.ReadFile(path)
	if err != nil {
		return err
	}
	if err := json.Unmarshal(raw, into); err != nil {
		return fmt.Errorf("%s is damaged: %w", path, err)
	}
	return nil
}

func writeJSON(path string, value any) error {
	raw, err := json.MarshalIndent(value, "", "  ")
	if err != nil {
		return err
	}
	return writeFile(path, append(raw, '\n'), 0o600)
}

// writeFile replaces a file in one step: after a crash there is the old one or the new one.
func writeFile(path string, content []byte, mode fs.FileMode) error {
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
		return err
	}
	draft, err := os.CreateTemp(filepath.Dir(path), ".draft-*")
	if err != nil {
		return err
	}
	defer os.Remove(draft.Name())
	_, err = draft.Write(content)
	err = errors.Join(err, draft.Chmod(mode), draft.Sync(), draft.Close())
	if err != nil {
		return err
	}
	return os.Rename(draft.Name(), path)
}
