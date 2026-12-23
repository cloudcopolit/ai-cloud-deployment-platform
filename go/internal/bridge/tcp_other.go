//go:build !linux

package bridge

import "net"

// tuned does nothing here: the bridge runs on Linux only, this is for the tests of developers.
func tuned(net.Conn) {}
