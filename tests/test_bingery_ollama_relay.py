from contextlib import contextmanager
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import secrets
from threading import Event, Thread

import pytest

import bingery_ollama_relay as relay


@contextmanager
def running(server):
    thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
    thread.start()
    try:
        yield server.server_port
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


@pytest.fixture
def tunnel(monkeypatch):
    token = secrets.token_urlsafe(32)
    requests = []
    finish_stream = Event()

    class Ollama(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            requests.append((self.path, self.headers.get("Authorization"), json.loads(body)))
            stream = json.loads(body).get("stream")
            self.send_response(200 if stream else 422)
            self.send_header("Content-Type", "application/x-ndjson" if stream else "application/json")
            self.end_headers()
            if stream:
                self.wfile.write(b'{"done":false}\n')
                finish_stream.wait(2)
                self.wfile.write(b'{"done":true}\n')
            else:
                self.wfile.write(b'{"error":"from Ollama"}')

    with running(ThreadingHTTPServer(("127.0.0.1", 0), Ollama)) as port:
        monkeypatch.setattr(relay, "OLLAMA_PORT", port)
        with running(relay.make_server(0, token, "bingery-test")) as proxy:
            client = HTTPConnection("127.0.0.1", proxy, timeout=2)
            try:
                yield client, {"Content-Type": "application/json", "Authorization": "Bearer " + token}, requests, finish_stream
            finally:
                finish_stream.set()
                client.close()


@pytest.mark.parametrize("token", [None, "", "short", "bad whitespace" * 4])
def test_relay_requires_configured_credential(token):
    with pytest.raises(ValueError, match="BINGERY_RELAY_TOKEN"):
        relay.make_server(0, token)


@pytest.mark.parametrize(("path", "body", "auth", "status"), [
    ("/api/chat", "{}", None, 401),
    ("/api/chat", "{}", "Bearer wrong", 401),
    ("/api/tags", "{}", True, 404),
    ("/api/chat", "{}", True, 403),
    ("/api/chat", '{"model":"other"}', True, 403),
    ("/api/chat", '{"model":"bingery-test","Model":"other"}', True, 403),
    ("/api/chat", "[1]", True, 400),
    ("/api/chat", "{", True, 400),
])
def test_relay_rejects_before_forwarding(tunnel, path, body, auth, status):
    client, headers, requests, _ = tunnel
    if auth is None:
        del headers["Authorization"]
    elif auth is not True:
        headers["Authorization"] = auth
    client.request("POST", path, body, headers)
    result = client.getresponse()
    assert result.status == status
    assert "from Ollama" not in result.read().decode()
    assert not requests


def test_relay_limits_size_before_reading(tunnel):
    client, headers, requests, _ = tunnel
    client.request("POST", "/api/chat", b"{}", {**headers, "Content-Length": str(relay.MAX_BODY + 1)})
    assert client.getresponse().status == 413
    assert not requests


def test_relay_preserves_upstream_status_and_tool_payload(tunnel):
    client, headers, requests, _ = tunnel
    data = {"model": "bingery-test", "stream": False, "messages": [], "tools": [{"type": "function"}]}
    client.request("POST", "/api/chat", json.dumps(data), headers)
    result = client.getresponse()
    assert result.status == 422
    assert json.load(result) == {"error": "from Ollama"}
    assert requests == [("/api/chat", None, data)]


def test_relay_serves_requests_after_the_launch_console_closes(tunnel, monkeypatch):
    client, _, _, _ = tunnel

    def closed_console(*args):
        raise BrokenPipeError("the launching console has closed")

    monkeypatch.setattr(BaseHTTPRequestHandler, "log_message", closed_console)
    client.request("POST", "/api/chat", "{}")
    assert client.getresponse().status == 401


def test_relay_forwards_stream_chunks_as_they_arrive(tunnel):
    client, headers, _, finish_stream = tunnel
    client.request("POST", "/api/chat", '{"model":"bingery-test","stream":true}', headers)
    result = client.getresponse()
    assert result.status == 200
    assert result.getheader("Content-Type") == "application/x-ndjson"
    assert result.readline() == b'{"done":false}\n'
    finish_stream.set()
    assert result.read() == b'{"done":true}\n'
