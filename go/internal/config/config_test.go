package config

import (
	"os"
	"path/filepath"
	"runtime"
	"testing"
)

func TestAnAccountIsPrivateAndCanBeForgotten(t *testing.T) {
	path := filepath.Join(t.TempDir(), "cloudpilot", "account.json")
	if account, err := Load(path); err != nil || account != (Account{}) {
		t.Fatal(account, err)
	}
	want := Account{API: "https://api.example.com", Token: "cpt_x"}
	for range 2 { // the second one replaces the first
		if err := Save(path, want); err != nil {
			t.Fatal(err)
		}
	}
	if got, err := Load(path); err != nil || got != want {
		t.Fatal(got, err)
	}
	info, err := os.Stat(path)
	if err != nil || (runtime.GOOS != "windows" && info.Mode().Perm() != 0o600) {
		t.Fatal(info.Mode(), err)
	}
	if left, _ := os.ReadDir(filepath.Dir(path)); len(left) != 1 {
		t.Fatalf("drafts stay behind: %v", left)
	}
	if Remove(path) != nil || Remove(path) != nil {
		t.Fatal("forgetting twice is fine")
	}
	if err := os.WriteFile(path, []byte("{"), 0o600); err != nil {
		t.Fatal(err)
	}
	if _, err := Load(path); err == nil {
		t.Fatal("a broken file is not an empty account")
	}
}
