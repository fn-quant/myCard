"""HTTP server entry point. Standard library only (Python 3.6+).

Run from the backend folder:
    python -m app.main            (default port 8000, override with PORT)
"""

import os
import socketserver
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs

from .api import Request, handle, parse_cookie_header
from .db import init_db
from .web import serve_static

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_DIR = os.path.dirname(BACKEND_DIR)
DEFAULT_DB_PATH = os.path.join(BACKEND_DIR, "data", "mycard.db")
DEFAULT_WEB_DIR = os.path.join(PROJECT_DIR, "web")


class Config(object):
    def __init__(self, db_path=DEFAULT_DB_PATH, web_dir=DEFAULT_WEB_DIR, ip_secret="dev-only-change-me",
                 rate_limit=5, rate_window=60):
        self.db_path = db_path
        self.web_dir = web_dir
        self.ip_secret = ip_secret
        self.rate_limit = rate_limit      # stored messages per IP hash per window
        self.rate_window = rate_window    # seconds

    @classmethod
    def from_env(cls):
        return cls(
            db_path=os.environ.get("MYCARD_DB_PATH", DEFAULT_DB_PATH),
            ip_secret=os.environ.get("MYCARD_IP_SECRET", "dev-only-change-me"),
        )


class Handler(BaseHTTPRequestHandler):
    server_version = "myCard/0.1"

    def do_GET(self):
        self._dispatch()

    do_POST = do_PUT = do_PATCH = do_DELETE = do_GET

    def _dispatch(self):
        config = self.server.config
        raw_path, _, query_string = self.path.partition("?")
        if raw_path == "/api" or raw_path.startswith("/api/"):
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length > 0 else b""
            req = Request(
                method=self.command,
                path=raw_path,
                query=parse_qs(query_string, keep_blank_values=True),
                headers=dict((k.lower(), v) for k, v in self.headers.items()),
                body=body,
                cookies=parse_cookie_header(self.headers.get("Cookie")),
                ip=self.client_address[0],
                config=config,
            )
            response = handle(req)
        else:
            response = serve_static(config.web_dir, self.command, raw_path)
        self._send(response)

    def _send(self, response):
        self.send_response(response.status)
        has_length = False
        for name, value in response.headers:
            if name.lower() == "content-length":
                has_length = True
            self.send_header(name, value)
        body = response.body or b""
        if response.status != 204 and not has_length:
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body and self.command != "HEAD":
            self.wfile.write(body)

    def log_message(self, format, *args):
        # Keep the console quiet; uncomment to see request lines.
        # sys.stderr.write("%s - %s\n" % (self.address_string(), format % args))
        pass


class Server(socketserver.ThreadingMixIn, HTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def server_bind(self):
        # Skip HTTPServer's getfqdn() call, which can be slow on Windows.
        socketserver.TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name = host
        self.server_port = port


def make_server(config, host="127.0.0.1", port=0):
    server = Server((host, port), Handler)
    server.config = config
    return server


def main():
    config = Config.from_env()
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8000"))
    init_db(config.db_path)
    server = make_server(config, host, port)
    print("myCard backend on http://%s:%d/  (db: %s)" % (host, port, config.db_path))
    sys.stdout.flush()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
