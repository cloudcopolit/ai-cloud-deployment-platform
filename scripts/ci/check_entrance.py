"""Does the entrance of a public container say what it has to, and change nothing else?

Starts nginx with modules/services/entrance.conf.tftpl in front of a small server and asks through
it. Needs `nginx` (on every runner of GitHub) and nothing from the internet; run by
infrastructure.yml.

    python scripts/ci/check_entrance.py
"""

from __future__ import annotations

import http.client
import http.server
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

TEMPLATE = (
    Path(__file__).resolve().parents[2]
    / "infrastructure/opentofu/modules/services/entrance.conf.tftpl"
)
HOST = "shop.example"
LARGE = 20_000_000


class Application(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_: object) -> None: ...

    def _answer(self, body: bytes) -> None:
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.headers.get("Upgrade") == "websocket":
            self.send_response(101)
            self.send_header("Upgrade", "websocket")
            self.send_header("Connection", "Upgrade")
            self.end_headers()
            self.wfile.write(self.rfile.read(5).upper())
            self.close_connection = True
        elif self.path == "/slow":
            self.send_response(200)
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            for part in (b"1\r\na\r\n", b"1\r\nb\r\n0\r\n\r\n"):
                self.wfile.write(part)
                self.wfile.flush()
                time.sleep(1)
        else:
            self._answer(f"{self.path}\n{self.headers}".encode())

    def do_POST(self) -> None:
        left = int(self.headers["Content-Length"])
        while left:
            left -= len(self.rfile.read(min(left, 65536)))
        self._answer(self.headers["Content-Length"].encode())


def free_port() -> int:
    with socket.socket() as one:
        one.bind(("127.0.0.1", 0))
        return int(one.getsockname()[1])


def ask(port: int, path: str = "/", body: bytes | None = None, **headers: str) -> tuple[int, str]:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    names = {name.replace("_", "-"): value for name, value in headers.items()}
    connection.request("POST" if body else "GET", path, body, names)
    answer = connection.getresponse()
    return answer.status, answer.read().decode()


def check(port: int, application: http.server.ThreadingHTTPServer) -> None:
    status, _ = ask(port)
    assert status == 502, f"before the application is there: {status}"
    threading.Thread(target=application.serve_forever, daemon=True).start()
    _, told = ask(
        port, "/a//b?x=%2F", Host=HOST, X_Forwarded_Proto="http", X_Forwarded_For="203.0.113.9"
    )
    lines = told.splitlines()
    assert lines[0] == "/a//b?x=%2F", f"the path changed: {lines[0]}"
    for line in (f"Host: {HOST}", "X-Forwarded-Proto: https", "X-Forwarded-For: 203.0.113.9"):
        assert line in lines, f"{line!r} is missing in {lines}"
    assert "Upgrade" not in told, told
    _, told = ask(port, Host="10.42.0.7:41080", User_Agent="ELB-HealthChecker/2.0")
    assert f"Host: {HOST}" in told.splitlines(), told
    assert ask(port, body=b"x" * LARGE) == (200, str(LARGE))

    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    started = time.monotonic()
    connection.request("GET", "/slow")
    answer = connection.getresponse()
    assert answer.read(1) == b"a"
    assert time.monotonic() - started < 0.9, "the first part waited for the last"

    with socket.create_connection(("127.0.0.1", port), timeout=20) as line:
        line.sendall(
            b"GET /ws HTTP/1.1\r\nHost: x\r\nConnection: Upgrade\r\nUpgrade: websocket\r\n\r\n"
        )
        said = b""
        while b"\r\n\r\n" not in said:
            said += line.recv(1024)
        assert said.startswith(b"HTTP/1.1 101"), said
        line.sendall(b"hello")
        rest = said.split(b"\r\n\r\n", 1)[1]
        while len(rest) < 5 and (more := line.recv(1024)):
            rest += more
        assert rest == b"HELLO", rest


def main() -> None:
    nginx = shutil.which("nginx") or sys.exit("nginx is not installed")
    port, behind = free_port(), free_port()
    text = TEMPLATE.read_text(encoding="utf-8")
    for name, value in {"port": port, "application": behind, "host": HOST}.items():
        assert f"${{{name}}}" in text, f"the template no longer has {name}"
        text = text.replace(f"${{{name}}}", str(value))
    assert "${" not in text, "the template has something this check does not know"
    with tempfile.TemporaryDirectory() as folder:
        settings = Path(folder) / "entrance.conf"
        settings.write_text(text.replace("/tmp/", f"{folder}/"), encoding="utf-8")  # noqa: S108
        process = subprocess.Popen(
            [nginx, "-c", str(settings), "-g", "daemon off;"], stderr=subprocess.PIPE, text=True
        )
        try:
            for _ in range(50):
                time.sleep(0.1)
                with socket.socket() as one:
                    if one.connect_ex(("127.0.0.1", port)) == 0:
                        break
            else:
                process.kill()
                sys.exit(f"nginx did not start: {process.communicate()[1]}")
            application = http.server.ThreadingHTTPServer(
                ("127.0.0.1", behind), Application, bind_and_activate=False
            )
            application.allow_reuse_address = True
            application.server_bind()
            check_before_it_listens(application, port)
        finally:
            process.terminate()
            process.wait(timeout=10)
    print("the entrance: scheme, host, health, large bodies, streams and sockets")


def check_before_it_listens(application: http.server.ThreadingHTTPServer, port: int) -> None:
    """Bound and not listening is what a container looks like while its application starts."""
    original = application.serve_forever

    def start(poll_interval: float = 0.5) -> None:
        application.server_activate()
        original(poll_interval)

    application.serve_forever = start  # type: ignore[method-assign]
    check(port, application)


if __name__ == "__main__":
    main()
