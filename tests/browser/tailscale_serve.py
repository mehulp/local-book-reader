"""A stand-in for `tailscale serve` (ADR 0007), for browser tests of Remote Access: HTTPS on
a port of its own, with a throwaway self-signed certificate, passing every request on to
the reader's server at 127.0.0.1 with the Host the browser sent, as Serve does."""

import http.client
import http.server
import shutil
import ssl
import subprocess
import threading
from pathlib import Path

# Not passed on, either way: they're about one connection, not the request.
HOP_BY_HOP = {"connection", "keep-alive", "proxy-connection", "transfer-encoding", "te", "trailer", "upgrade"}


def make_certificate(folder: Path, name: str) -> tuple[Path, Path]:
    """A self-signed certificate for `name`, and its key, made with openssl."""
    if shutil.which("openssl") is None:
        raise RuntimeError("openssl is needed to stand in for tailscale serve")
    certificate, key = folder / "serve.crt", folder / "serve.key"
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
         "-keyout", str(key), "-out", str(certificate),
         "-subj", f"/CN={name}", "-addext", f"subjectAltName=DNS:{name}"],
        check=True, capture_output=True,
    )
    return certificate, key


class TailscaleServe:
    """Listens on a free port of 127.0.0.1 over HTTPS (`port`), and passes requests on to
    the reader at the address given to `forward_to`. Its port is known first, so the reader
    can be told its allowed host before it starts."""

    def __init__(self, certificate: Path, key: str | Path):
        self.target_port: int | None = None
        proxy = self

        class Forward(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"  # keeps connections open, as browsers expect

            def forward(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else None
                headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP_BY_HOP}
                upstream = http.client.HTTPConnection("127.0.0.1", proxy.target_port, timeout=30)
                try:
                    upstream.request(self.command, self.path, body=body, headers=headers)  # Host kept as sent
                    answer = upstream.getresponse()
                    content = answer.read()
                finally:
                    upstream.close()
                self.send_response(answer.status, answer.reason)
                for name, value in answer.getheaders():
                    if name.lower() not in HOP_BY_HOP | {"content-length"}:
                        self.send_header(name, value)
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(content)

            do_GET = do_HEAD = do_POST = do_PUT = do_DELETE = do_PATCH = forward

            def setup(self) -> None:
                self.request.do_handshake()  # here, on this connection's thread
                super().setup()

            def handle(self) -> None:
                try:
                    super().handle()
                except (ssl.SSLError, ConnectionError):
                    pass  # a connection the browser opened and dropped

            def log_message(self, *_) -> None:
                pass

        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(str(certificate), str(key))

        class Server(http.server.ThreadingHTTPServer):
            daemon_threads = True

            def get_request(self):
                # Wrapped as accepted, with the handshake left to the connection's own
                # thread: one that stalls (a browser's spare connection) holds up no other.
                connection, address = self.socket.accept()
                return context.wrap_socket(connection, server_side=True, do_handshake_on_connect=False), address

            def handle_error(self, request, client_address) -> None:
                pass  # a handshake the browser gave up on

        self._server = Server(("127.0.0.1", 0), Forward)
        self.port = self._server.server_address[1]

    def forward_to(self, base_url: str) -> None:
        """Pass requests on to the reader's server at `base_url` (http://127.0.0.1:<port>)."""
        self.target_port = int(base_url.rsplit(":", 1)[1])

    def __enter__(self) -> "TailscaleServe":
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *_) -> None:
        self._server.shutdown()
        self._server.server_close()
