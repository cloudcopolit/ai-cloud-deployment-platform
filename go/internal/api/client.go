// Package api calls CloudPilot's HTTP API with an API token.
package api

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"strconv"
	"strings"
	"time"
)

const (
	attempts    = 5        // for reads; a write is sent once
	mostAnswer  = 16 << 20 // bytes of one answer
	longestWait = 30 * time.Second
)

// Error is a refusal in the API's own words.
type Error struct {
	Status  int
	Code    string
	Message string
}

func (e *Error) Error() string { return e.Message }

// Client is safe for use by several goroutines.
type Client struct {
	base  string
	token string
	agent string
	http  *http.Client
	// Pause is time.Sleep that ends with the context; tests replace it.
	Pause func(context.Context, time.Duration) error
}

// New refuses addresses that would send the token over the network in the clear.
func New(address, token, version string) (*Client, error) {
	u, err := url.Parse(strings.TrimRight(address, "/"))
	if err != nil || u.Host == "" || (u.Scheme != "https" && u.Scheme != "http") {
		return nil, fmt.Errorf("%q is not the address of an API", address)
	}
	if u.Scheme == "http" && !isLocal(u.Hostname()) {
		return nil, fmt.Errorf("%s has to start with https://, or the token could be read on the way", address)
	}
	return &Client{
		base:  u.String(),
		token: token,
		agent: "cloudpilot-cli/" + version,
		http: &http.Client{
			Timeout: 60 * time.Second,
			// the API never redirects; whoever does should not get the token
			CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
		},
		Pause: Sleep,
	}, nil
}

func isLocal(host string) bool {
	ip := net.ParseIP(host)
	return host == "localhost" || (ip != nil && ip.IsLoopback())
}

// Sleep waits, or returns the context's error if that ends first.
func Sleep(ctx context.Context, d time.Duration) error {
	timer := time.NewTimer(d)
	defer timer.Stop()
	select {
	case <-ctx.Done():
		return ctx.Err()
	case <-timer.C:
		return nil
	}
}

// Do sends one request and reads the answer into out, which may be nil.
func (c *Client) Do(ctx context.Context, method, path string, body, out any) error {
	var payload []byte
	if body != nil {
		var err error
		if payload, err = json.Marshal(body); err != nil {
			return err
		}
	}
	for attempt := 1; ; attempt++ {
		wait, err := c.once(ctx, method, path, payload, out)
		if err == nil || wait < 0 || attempt == attempts || method != http.MethodGet {
			return err
		}
		if wait == 0 {
			wait = time.Second << (attempt - 1)
		}
		if err := c.Pause(ctx, min(wait, longestWait)); err != nil {
			return err
		}
	}
}

// once returns how long to wait before another try: 0 lets the caller decide, less than 0
// means that trying again would not help.
func (c *Client) once(ctx context.Context, method, path string, payload []byte, out any) (time.Duration, error) {
	req, err := http.NewRequestWithContext(ctx, method, c.base+path, bytes.NewReader(payload))
	if err != nil {
		return -1, err
	}
	req.Header.Set("Authorization", "Bearer "+c.token)
	req.Header.Set("User-Agent", c.agent)
	req.Header.Set("Accept", "application/json")
	if payload != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	res, err := c.http.Do(req)
	if err != nil {
		if ctx.Err() != nil {
			return -1, ctx.Err()
		}
		var failed *url.Error
		if errors.As(err, &failed) {
			err = failed.Err // without the address, which the message names already
		}
		return 0, fmt.Errorf("CloudPilot does not answer at %s: %w", c.base, err)
	}
	defer res.Body.Close()
	raw, err := io.ReadAll(io.LimitReader(res.Body, mostAnswer))
	if err != nil {
		return 0, fmt.Errorf("the answer of CloudPilot broke off: %w", err)
	}
	if res.StatusCode >= 300 {
		return retryAfter(res), refusal(res.StatusCode, raw)
	}
	if out == nil || res.StatusCode == http.StatusNoContent {
		return -1, nil
	}
	if err := json.Unmarshal(raw, out); err != nil {
		return -1, fmt.Errorf("CloudPilot's answer is not what this version of the program expects: %w", err)
	}
	return -1, nil
}

func retryAfter(res *http.Response) time.Duration {
	switch res.StatusCode {
	case http.StatusTooManyRequests, http.StatusBadGateway, http.StatusServiceUnavailable, http.StatusGatewayTimeout:
		seconds, _ := strconv.Atoi(res.Header.Get("Retry-After"))
		return max(0, time.Duration(seconds)*time.Second)
	default:
		return -1
	}
}

func refusal(status int, raw []byte) error {
	var envelope struct {
		Error struct{ Code, Message string }
	}
	if json.Unmarshal(raw, &envelope) != nil || envelope.Error.Message == "" {
		envelope.Error.Message = fmt.Sprintf("CloudPilot answered with HTTP %d.", status)
	}
	return &Error{Status: status, Code: envelope.Error.Code, Message: envelope.Error.Message}
}
