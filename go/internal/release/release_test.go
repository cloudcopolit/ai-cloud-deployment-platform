package release

import (
	"archive/tar"
	"bytes"
	"compress/gzip"
	"context"
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/sha256"
	"crypto/sha512"
	"crypto/x509"
	"encoding/base64"
	"encoding/hex"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

const archive = "cloudpilot-agent_linux_amd64.tar.gz"

func packed(t *testing.T, name, content string) []byte {
	t.Helper()
	var out bytes.Buffer
	zipped := gzip.NewWriter(&out)
	files := tar.NewWriter(zipped)
	_ = files.WriteHeader(&tar.Header{Name: name, Typeflag: tar.TypeReg, Mode: 0o755, Size: int64(len(content))})
	_, _ = files.Write([]byte(content))
	_ = files.Close()
	_ = zipped.Close()
	return out.Bytes()
}

// published serves a release and gives the key it is signed with.
func published(t *testing.T, version string, files map[string][]byte) (folder, key string) {
	t.Helper()
	signer, err := ecdsa.GenerateKey(elliptic.P384(), rand.Reader)
	if err != nil {
		t.Fatal(err)
	}
	sum := sha256.Sum256(files[archive])
	list := []byte(firstLine + version + "\n" + hex.EncodeToString(sum[:]) + "  " + archive + "\n")
	whole := sha512.Sum384(list)
	mark, err := ecdsa.SignASN1(rand.Reader, signer, whole[:])
	if err != nil {
		t.Fatal(err)
	}
	for name, content := range map[string][]byte{List: list, Signature: mark} {
		if _, there := files[name]; !there {
			files[name] = content
		}
	}
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		content, there := files[strings.TrimPrefix(r.URL.Path, "/r/")]
		if !there {
			w.WriteHeader(http.StatusNotFound)
			return
		}
		_, _ = w.Write(content)
	}))
	t.Cleanup(server.Close)
	public, err := x509.MarshalPKIXPublicKey(signer.Public())
	if err != nil {
		t.Fatal(err)
	}
	return server.URL + "/r/", base64.StdEncoding.EncodeToString(public)
}

func TestAReleaseIsTakenOnlyWhenEverythingFits(t *testing.T) {
	ctx := context.Background()
	good := packed(t, "cloudpilot-agent", "the program")
	folder, key := published(t, "0.2.0", map[string][]byte{archive: good})
	program, err := Program(ctx, key, folder, "0.2.0", archive, "cloudpilot-agent")
	if err != nil || string(program) != "the program" {
		t.Fatal(string(program), err)
	}
	_, stranger := published(t, "0.2.0", map[string][]byte{archive: good})
	forged := []byte(firstLine + "0.2.0\n")
	for why, try := range map[string]func() (string, string, string, string){
		"not signed by": func() (string, string, string, string) { return stranger, folder, "0.2.0", archive },
		"not version":   func() (string, string, string, string) { return key, folder, "0.3.0", archive },
		"has no other":  func() (string, string, string, string) { return key, folder, "0.2.0", "other" },
		"built without": func() (string, string, string, string) { return "", folder, "0.2.0", archive },
		"HTTP 404":      func() (string, string, string, string) { return key, folder + "missing", "0.2.0", archive },
		"https://":      func() (string, string, string, string) { return key, "http://example.com", "0.2.0", archive },
		"the release is not signed": func() (string, string, string, string) {
			other, key := published(t, "0.2.0", map[string][]byte{archive: good, List: forged})
			return key, other, "0.2.0", archive
		},
	} {
		key, folder, version, file := try()
		if _, err := Program(ctx, key, folder, version, file, "cloudpilot-agent"); err == nil || !strings.Contains(err.Error(), why) {
			t.Errorf("wanted %q, got %v", why, err)
		}
	}
	// exchanged after the list was signed
	files := map[string][]byte{archive: good}
	folder, key = published(t, "0.2.0", files)
	files[archive] = packed(t, "cloudpilot-agent", "something else")
	if _, err := Program(ctx, key, folder, "0.2.0", archive, "cloudpilot-agent"); err == nil || !strings.Contains(err.Error(), "not the file") {
		t.Error(err)
	}
	folder, key = published(t, "0.2.0", map[string][]byte{archive: packed(t, "readme", "x")})
	if _, err := Program(ctx, key, folder, "0.2.0", archive, "cloudpilot-agent"); err == nil || !strings.Contains(err.Error(), "has no cloudpilot-agent") {
		t.Error(err)
	}
}

func TestVersionsAreComparedAsNumbers(t *testing.T) {
	for _, c := range []struct {
		version, than string
		newer         bool
	}{
		{"0.10.0", "0.9.9", true}, {"1.0.0", "0.99.99", true}, {"0.1.1", "0.1.1", false}, {"0.1.0", "0.1.1", false},
		{"0.1.0", "dev", true}, {"latest", "0.1.0", false}, {"1.0", "0.1.0", false},
	} {
		if Newer(c.version, c.than) != c.newer {
			t.Errorf("%+v", c)
		}
	}
}
