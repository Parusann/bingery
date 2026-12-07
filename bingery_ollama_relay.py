"""Forward authenticated Bingery chat requests to the local Ollama server."""

import argparse
import hmac
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import re
import sys


OLLAMA_PORT = 11434
MAX_BODY = 2 * 1024 * 1024


class ChatHandler(BaseHTTPRequestHandler):
    timeout = 30

    def log_message(self, format, *args):
        # The relay outlives its launcher. A closed Windows console pipe
        # must not interrupt send_response before it writes the HTTP headers.
        if sys.stderr is not None:
            try:
                super().log_message(format, *args)
            except (OSError, ValueError):
                pass

    def reject(self, status, message):
        payload = json.dumps({"error": message}).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        if status == 401:
            self.send_header("WWW-Authenticate", "Bearer")
        self.end_headers()
        self.wfile.write(payload)

    def do_POST(self):
        if self.path != "/api/chat":
            return self.reject(404, "Unknown endpoint.")
        auth = self.headers.get_all("Authorization", [])
        if len(auth) != 1 or not hmac.compare_digest(auth[0].encode("latin-1"), self.server.authorization):
            return self.reject(401, "Authorization required.")
        if self.headers.get_content_type() != "application/json":
            return self.reject(415, "Expected a JSON body.")
        lengths = self.headers.get_all("Content-Length", [])
        if "Transfer-Encoding" in self.headers or len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,10}", lengths[0]):
            return self.reject(400, "Expected one Content-Length header.")
        size = int(lengths[0])
        if size > MAX_BODY:
            return self.reject(413, "Request is too large.")
        body = self.rfile.read(size)
        try:
            data = json.loads(body.decode("utf-8"))
        except (ValueError, RecursionError):
            return self.reject(400, "Invalid JSON.")
        if len(body) != size or not isinstance(data, dict):
            return self.reject(400, "Expected a JSON object.")
        if self.server.model:
            # Go's JSON decoder also accepts case-insensitive field names.
            if data.get("model") != self.server.model or any(k != "model" and k.casefold() == "model" for k in data):
                return self.reject(403, "Model is unavailable.")

        upstream = HTTPConnection("127.0.0.1", OLLAMA_PORT, timeout=180)
        started = False
        try:
            upstream.request("POST", "/api/chat", body, {"Content-Type": "application/json"})
            response = upstream.getresponse()
            self.send_response(response.status)
            self.send_header("Content-Type", response.getheader("Content-Type", "application/json"))
            # HTTP/1.0 closes the downstream response after the last chunk.
            self.end_headers()
            started = True
            while chunk := response.read1(64 * 1024):
                self.wfile.write(chunk)
        except (OSError, HTTPException):
            if not started:
                self.reject(502, "Local AI service is unavailable.")
        finally:
            upstream.close()


def make_server(port, token, model=None):
    if not token or not re.fullmatch(r"[A-Za-z0-9._~+/=-]{32,}", token):
        raise ValueError("Set BINGERY_RELAY_TOKEN to a random bearer token of at least 32 characters.")
    server = ThreadingHTTPServer(("127.0.0.1", port), ChatHandler)
    server.authorization = ("Bearer " + token).encode("ascii")
    server.model = model
    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=11435)
    args = parser.parse_args()
    try:
        server = make_server(args.port, os.getenv("BINGERY_RELAY_TOKEN"), os.getenv("OLLAMA_MODEL"))
    except ValueError as exc:
        parser.exit(2, f"{exc}\n")
    with server:
        server.serve_forever()
