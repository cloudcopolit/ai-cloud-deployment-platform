package agent

import (
	"crypto/aes"
	"crypto/cipher"
	"crypto/ecdh"
	"crypto/hkdf"
	"crypto/sha256"
	"encoding/base64"
	"errors"
	"fmt"
	"strings"
)

const (
	sealVersion = "cps1"
	sealInfo    = "cloudpilot sealed value v1"
	keySize     = 32
	nonceSize   = 12
)

// open reads a value that was sealed for this server. The context names the environment and the
// variable, so a value does not open anywhere else.
func (id *Identity) open(sealed, context string) (string, error) {
	version, body, _ := strings.Cut(sealed, ".")
	raw, err := base64.StdEncoding.DecodeString(body)
	if version != sealVersion || err != nil || len(raw) < keySize+nonceSize {
		return "", errors.New("it is not a sealed value")
	}
	own, err := ecdh.X25519().NewPrivateKey(id.Sealing)
	if err != nil {
		return "", err
	}
	ephemeral, err := ecdh.X25519().NewPublicKey(raw[:keySize])
	if err != nil {
		return "", err
	}
	shared, err := own.ECDH(ephemeral)
	if err != nil {
		return "", err
	}
	salt := append(append([]byte{}, raw[:keySize]...), own.PublicKey().Bytes()...)
	key, err := hkdf.Key(sha256.New, shared, salt, sealInfo, keySize)
	if err != nil {
		return "", err
	}
	block, err := aes.NewCipher(key)
	if err != nil {
		return "", err
	}
	box, err := cipher.NewGCM(block)
	if err != nil {
		return "", err
	}
	value, err := box.Open(nil, raw[keySize:keySize+nonceSize], raw[keySize+nonceSize:], []byte(context))
	if err != nil {
		return "", errors.New("it was sealed for another server or another name")
	}
	return string(value), nil
}

// openAll reads the secrets of an environment.
func (id *Identity) openAll(sealed map[string]string, environment string) (map[string]string, error) {
	values := make(map[string]string, len(sealed))
	for name, text := range sealed {
		value, err := id.open(text, environment+"/"+name)
		if err != nil {
			return nil, fmt.Errorf("the secret %s cannot be read: %w. Enter it again in CloudPilot", name, err)
		}
		values[name] = value
	}
	return values, nil
}
