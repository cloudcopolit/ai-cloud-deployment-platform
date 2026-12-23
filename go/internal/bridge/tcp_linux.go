package bridge

import (
	"net"
	"syscall"
	"time"
)

const userTimeout = 0x12 // TCP_USER_TIMEOUT, which package syscall does not name

// tuned makes a connection notice that the other server is gone, whether something is on its way
// (what is not confirmed in time ends it) or nothing is (it asks from time to time).
func tuned(conn net.Conn) {
	tcp, ok := conn.(*net.TCPConn)
	if !ok {
		return
	}
	_ = tcp.SetKeepAliveConfig(net.KeepAliveConfig{Enable: true, Idle: beat, Interval: beat, Count: 2})
	if raw, err := tcp.SyscallConn(); err == nil {
		_ = raw.Control(func(fd uintptr) {
			_ = syscall.SetsockoptInt(int(fd), syscall.IPPROTO_TCP, userTimeout, int(silence/time.Millisecond))
		})
	}
}
