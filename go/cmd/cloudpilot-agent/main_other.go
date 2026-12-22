//go:build !linux

// Command cloudpilot-agent runs on Linux servers only.
package main

import "log"

func main() { log.Fatal("cloudpilot-agent runs on Linux servers only") }
