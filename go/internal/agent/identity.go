// Package agent runs on a customer's own server. It asks CloudPilot for work, checks that a
// person approved it and that CloudPilot signed it for this server, and turns a description of an
// environment into containers. It cannot be told to run a command of the server itself.
package agent

import (
	"crypto/ecdh"
	"crypto/ed25519"
	"crypto/rand"
	"encoding/base64"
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
	// what orders have to be signed with
	CloudPilot []byte `json:"cloudpilot"`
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
	if len(id.Key) != ed25519.SeedSize || len(id.CloudPilot) != ed25519.PublicKeySize || id.ServerID == "" {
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
