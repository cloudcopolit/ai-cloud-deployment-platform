// Package release decides whether a downloaded program is one that CloudPilot published. A release
// has one list: its first line names the version, the others the fingerprint of each archive. The
// list is signed with a key that is in AWS KMS and that only the release workflow may use.
package release

import (
	"archive/tar"
	"bytes"
	"compress/gzip"
	"context"
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/sha256"
	"crypto/sha512"
	"crypto/x509"
	"encoding/base64"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"net/http"
	"regexp"
	"strconv"
	"strings"
	"time"

	"github.com/cloudcopolit/ai-cloud-deployment-platform/go/internal/web"
)

const (
	// List and Signature are the names of the two files next to the archives.
	List      = "checksums.txt"
	Signature = "checksums.txt.sig"

	firstLine   = "# CloudPilot programs "
	mostList    = 64 << 10
	mostArchive = 64 << 20
	mostProgram = 200 << 20
	longest     = 10 * time.Minute
)

var number = regexp.MustCompile(`^(\d{1,6})\.(\d{1,6})\.(\d{1,6})$`)

// Newer says whether one version comes after another. What is no version is older than any.
func Newer(version, than string) bool {
	a, b := number.FindStringSubmatch(version), number.FindStringSubmatch(than)
	if a == nil || b == nil {
		return a != nil
	}
	for i := 1; i < len(a); i++ {
		x, _ := strconv.Atoi(a[i])
		y, _ := strconv.Atoi(b[i])
		if x != y {
			return x > y
		}
	}
	return false
}

// Program downloads one program of one release from a folder and gives it back when the list is
// signed with the key, is of that version, and has the fingerprint of the archive.
func Program(ctx context.Context, key, folder, version, archive, name string) ([]byte, error) {
	folder = strings.TrimRight(folder, "/")
	list, err := fetch(ctx, folder+"/"+List, mostList)
	if err != nil {
		return nil, err
	}
	mark, err := fetch(ctx, folder+"/"+Signature, mostList)
	if err != nil {
		return nil, err
	}
	wanted, err := fingerprint(key, list, mark, version, archive)
	if err != nil {
		return nil, err
	}
	packed, err := fetch(ctx, folder+"/"+archive, mostArchive)
	if err != nil {
		return nil, err
	}
	if sum := sha256.Sum256(packed); hex.EncodeToString(sum[:]) != wanted {
		return nil, fmt.Errorf("%s is not the file CloudPilot published", archive)
	}
	return unpack(packed, name)
}

// fingerprint reads the list only after its signature.
func fingerprint(key string, list, mark []byte, version, archive string) (string, error) {
	raw, err := base64.StdEncoding.DecodeString(key)
	if err != nil || len(raw) == 0 {
		return "", errors.New("this program was built without the key of CloudPilot's releases")
	}
	found, err := x509.ParsePKIXPublicKey(raw)
	if err != nil {
		return "", err
	}
	public, ok := found.(*ecdsa.PublicKey)
	sum := sha512.Sum384(list)
	if !ok || public.Curve != elliptic.P384() || !ecdsa.VerifyASN1(public, sum[:], mark) {
		return "", errors.New("the release is not signed by CloudPilot")
	}
	first, rest, _ := strings.Cut(string(list), "\n")
	if first != firstLine+version {
		return "", fmt.Errorf("the release is not version %s", version)
	}
	for line := range strings.Lines(rest) {
		if sum, name, _ := strings.Cut(strings.TrimSpace(line), "  "); name == archive {
			return sum, nil
		}
	}
	return "", fmt.Errorf("the release has no %s", archive)
}

// fetch follows redirects, unlike calls with credentials: releases are often on another host.
func fetch(ctx context.Context, address string, most int64) ([]byte, error) {
	if _, err := web.Address(address); err != nil {
		return nil, err
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, address, nil)
	if err != nil {
		return nil, err
	}
	res, err := (&http.Client{Timeout: longest}).Do(req)
	if err != nil {
		return nil, err
	}
	defer res.Body.Close()
	if res.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("%s answered with HTTP %d", address, res.StatusCode)
	}
	raw, err := io.ReadAll(io.LimitReader(res.Body, most+1))
	if err == nil && int64(len(raw)) > most {
		err = fmt.Errorf("%s is too large", address)
	}
	return raw, err
}

func unpack(packed []byte, name string) ([]byte, error) {
	plain, err := gzip.NewReader(bytes.NewReader(packed))
	if err != nil {
		return nil, err
	}
	files := tar.NewReader(io.LimitReader(plain, mostProgram))
	for {
		file, err := files.Next()
		if err != nil {
			return nil, fmt.Errorf("the archive has no %s: %w", name, err)
		}
		if file.Name == name && file.Typeflag == tar.TypeReg {
			return io.ReadAll(files)
		}
	}
}
