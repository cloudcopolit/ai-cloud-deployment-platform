package web

import (
	"context"
	"errors"
	"testing"
	"time"
)

func TestCredentialsAreNotSentInTheClear(t *testing.T) {
	for address, ok := range map[string]bool{
		"https://api.example.com":  true,
		"http://localhost:8000":    true,
		"http://127.0.0.1:8000":    true,
		"http://[::1]:8000":        true,
		"http://api.example.com":   false,
		"http://localhost.evil.io": false,
		"ftp://api.example.com":    false,
		"api.example.com":          false,
		"":                         false,
	} {
		if _, err := Address(address); (err == nil) != ok {
			t.Errorf("Address(%q): %v", address, err)
		}
	}
	if got, _ := Address("https://api.example.com/"); got != "https://api.example.com" {
		t.Error(got)
	}
}

func TestSleepEndsWithItsContext(t *testing.T) {
	ctx, stop := context.WithCancel(context.Background())
	if err := Sleep(ctx, time.Millisecond); err != nil {
		t.Fatal(err)
	}
	stop()
	if err := Sleep(ctx, time.Hour); !errors.Is(err, context.Canceled) {
		t.Fatal(err)
	}
}
