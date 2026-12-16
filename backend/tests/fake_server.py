"""A local HTTP server that plays back scripted provider replies and records requests."""

import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


@dataclass
class Reply:
    body: Any
    status: int = 200
    content_type: str = "application/json"

    def encode(self) -> bytes:
        if isinstance(self.body, bytes):
            return self.body
        return (self.body if isinstance(self.body, str) else json.dumps(self.body)).encode()


def sse(*events: tuple[str | None, Any]) -> Reply:
    """A server-sent event stream of (event name, data) pairs."""
    lines = []
    for name, data in events:
        if name:
            lines.append(f"event: {name}\n")
        lines.append(f"data: {data if isinstance(data, str) else json.dumps(data)}\n\n")
    return Reply("".join(lines), content_type="text/event-stream")


def ndjson(*items: Any) -> Reply:
    return Reply("".join(json.dumps(i) + "\n" for i in items), content_type="application/x-ndjson")


@dataclass
class FakeServer:
    url: str
    # Replies for each path, used in order. The last one repeats.
    routes: dict[str, list[Reply]] = field(default_factory=dict)
    requests: list[tuple[str, dict[str, Any]]] = field(default_factory=list)

    def on(self, path: str, *replies: Reply) -> None:
        self.routes[path] = list(replies)

    def bodies(self, path: str) -> list[dict[str, Any]]:
        return [body for requested, body in self.requests if requested == path]


@contextmanager
def run_fake_server() -> Iterator[FakeServer]:
    class Handler(BaseHTTPRequestHandler):
        def respond(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length) or b"{}")
            path = self.path.split("?")[0]
            fake.requests.append((path, body))
            replies = fake.routes.get(path)
            if not replies:
                reply = Reply({"error": f"no script for {path}"}, 500)
            else:
                reply = replies.pop(0) if len(replies) > 1 else replies[0]
            data = reply.encode()
            self.send_response(reply.status)
            self.send_header("Content-Type", reply.content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("x-should-retry", "false")  # keep SDK retries from slowing tests
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = respond

        def log_message(self, format: str, *args: Any) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    fake = FakeServer(f"http://127.0.0.1:{server.server_port}")
    thread = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
    thread.start()
    try:
        yield fake
    finally:
        server.shutdown()
        server.server_close()
