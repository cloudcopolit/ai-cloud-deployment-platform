package bridge

import (
	"crypto/ed25519"
	"crypto/rand"
	"crypto/tls"
	"crypto/x509"
	"crypto/x509/pkix"
	"errors"
	"fmt"
	"io/fs"
	"math/big"
	"time"
)

// Keys are what a server shows to the others of one environment. They are made for this one
// environment and signed with the server's own key, which never comes near the bridge: whoever
// takes over the bridge of one environment is nobody anywhere else.
type Keys struct {
	Key         []byte `json:"key"` // seed, Ed25519
	Certificate []byte `json:"certificate"`
}

// as long as the server's own key, which has no end either; the plan says who may still come
const lifetime = 20 * 365 * 24 * time.Hour

func nameOf(server string) pkix.Name { return pkix.Name{CommonName: "cloudpilot server " + server} }

func hostOf(app string) string { return app + ".bridge.cloudpilot" }

// EnsureKeys makes the keys for this environment once.
func (f Folder) EnsureKeys(own ed25519.PrivateKey, server, app string) error {
	var keys Keys
	err := read(f.keys(), &keys)
	if err == nil || !errors.Is(err, fs.ErrNotExist) {
		return err
	}
	public, key, err := ed25519.GenerateKey(rand.Reader)
	if err != nil {
		return err
	}
	now := time.Now()
	leaf := &x509.Certificate{
		SerialNumber: big.NewInt(now.UnixNano()),
		Subject:      pkix.Name{CommonName: "bridge of " + app},
		DNSNames:     []string{hostOf(app)},
		NotBefore:    now.Add(-24 * time.Hour), // clocks differ
		NotAfter:     now.Add(lifetime),
		KeyUsage:     x509.KeyUsageDigitalSignature,
		ExtKeyUsage:  []x509.ExtKeyUsage{x509.ExtKeyUsageServerAuth, x509.ExtKeyUsageClientAuth},
	}
	keys.Key = key.Seed()
	if keys.Certificate, err = x509.CreateCertificate(rand.Reader, leaf, authority(server), public, own); err != nil {
		return err
	}
	return write(f.keys(), keys)
}

// authority describes a server as somebody who signs certificates.
func authority(server string) *x509.Certificate {
	now := time.Now()
	return &x509.Certificate{
		SerialNumber:          big.NewInt(1),
		Subject:               nameOf(server),
		NotBefore:             now.Add(-24 * time.Hour),
		NotAfter:              now.Add(lifetime),
		IsCA:                  true,
		BasicConstraintsValid: true,
		KeyUsage:              x509.KeyUsageCertSign,
	}
}

// trusted is a list of the servers whose signature counts. A certificate for each of their public
// keys is made up here: an entry of this list is believed for its key, not for who signed it.
func trusted(peers []Peer) (*x509.CertPool, error) {
	_, throwaway, err := ed25519.GenerateKey(rand.Reader)
	if err != nil {
		return nil, err
	}
	pool := x509.NewCertPool()
	for _, p := range peers {
		if len(p.Key) != ed25519.PublicKeySize {
			return nil, fmt.Errorf("the key of %s cannot be read", p.Name)
		}
		about := authority(p.ID)
		raw, err := x509.CreateCertificate(rand.Reader, about, about, ed25519.PublicKey(p.Key), throwaway)
		if err != nil {
			return nil, err
		}
		root, err := x509.ParseCertificate(raw)
		if err != nil {
			return nil, err
		}
		pool.AddCert(root)
	}
	return pool, nil
}

func (f Folder) certificate() (tls.Certificate, error) {
	var keys Keys
	if err := read(f.keys(), &keys); err != nil {
		return tls.Certificate{}, err
	}
	if len(keys.Key) != ed25519.SeedSize {
		return tls.Certificate{}, errors.New("the key of the bridge is damaged")
	}
	return tls.Certificate{Certificate: [][]byte{keys.Certificate}, PrivateKey: ed25519.NewKeyFromSeed(keys.Key)}, nil
}

// answering is how the main server shows itself, and whom it lets in.
func (f Folder) answering(c Config) (*tls.Config, error) {
	own, err := f.certificate()
	if err != nil {
		return nil, err
	}
	callers, err := trusted(c.Peers)
	if err != nil {
		return nil, err
	}
	return &tls.Config{
		MinVersion:   tls.VersionTLS13,
		Certificates: []tls.Certificate{own},
		ClientAuth:   tls.RequireAndVerifyClientCert,
		ClientCAs:    callers,
		// a server that is no longer in the plan must not come back with an old ticket
		SessionTicketsDisabled: true,
	}, nil
}

// calling is how another server shows itself, and whom it believes to be the main one.
func (f Folder) calling(c Config) (*tls.Config, error) {
	own, err := f.certificate()
	if err != nil {
		return nil, err
	}
	if c.Main == nil {
		return nil, errors.New("there is no main server to call")
	}
	main, err := trusted([]Peer{*c.Main})
	if err != nil {
		return nil, err
	}
	return &tls.Config{
		MinVersion:   tls.VersionTLS13,
		Certificates: []tls.Certificate{own},
		RootCAs:      main,
		ServerName:   hostOf(c.App),
	}, nil
}

// callerOf is the server whose key signed what the caller shows. What the caller writes into the
// certificate itself is not asked.
func callerOf(state tls.ConnectionState, peers []Peer) (Peer, error) {
	if len(state.VerifiedChains) > 0 {
		chain := state.VerifiedChains[0]
		for _, p := range peers {
			if chain[len(chain)-1].Subject.CommonName == nameOf(p.ID).CommonName {
				return p, nil
			}
		}
	}
	return Peer{}, errors.New("nobody the plan knows")
}
