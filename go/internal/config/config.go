// Package config keeps the token of one person on their own machine.
package config

import (
	"encoding/json"
	"errors"
	"io/fs"
	"os"
	"path/filepath"
)

// Account is where CloudPilot is and who this machine is there. The token belongs to that
// address: it is never sent to another one.
type Account struct {
	API   string `json:"api"`
	Token string `json:"token"`
}

// Path of the file in the person's own configuration folder.
func Path() (string, error) {
	folder, err := os.UserConfigDir()
	return filepath.Join(folder, "cloudpilot", "account.json"), err
}

// Load returns an empty account when nobody has signed in.
func Load(path string) (Account, error) {
	var account Account
	raw, err := os.ReadFile(path)
	if errors.Is(err, fs.ErrNotExist) {
		return account, nil
	}
	if err != nil {
		return account, err
	}
	return account, json.Unmarshal(raw, &account)
}

// Save writes a file only this person can read, and never half of it.
func Save(path string, account Account) error {
	raw, err := json.MarshalIndent(account, "", "  ")
	if err != nil {
		return err
	}
	folder := filepath.Dir(path)
	if err := os.MkdirAll(folder, 0o700); err != nil {
		return err
	}
	draft, err := os.CreateTemp(folder, ".account-*") // 0600 from the start
	if err != nil {
		return err
	}
	defer os.Remove(draft.Name())
	_, err = draft.Write(append(raw, '\n'))
	if err = errors.Join(err, draft.Close()); err != nil {
		return err
	}
	return os.Rename(draft.Name(), path)
}

// Remove signs out.
func Remove(path string) error {
	if err := os.Remove(path); err != nil && !errors.Is(err, fs.ErrNotExist) {
		return err
	}
	return nil
}
