"""A local web editor. Run: grammar-check --serve

Serves the editor and one endpoint, POST /api/check. It listens on 127.0.0.1
only, so text never leaves the computer.
"""
from __future__ import annotations

import json
import socket
import sys
import threading
import webbrowser
from dataclasses import asdict
from functools import partial
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from pathlib import Path

from ..engine import Checker
from ..models import Finding
from ..rules import RULES

MAX_TEXT = 1_000_000  # characters
LOCAL_HOSTS = {"127.0.0.1", "localhost"}


def utf16_offsets(text: str) -> list[int]:
    """offsets[i] is the UTF-16 position of code point i; one extra entry for the end."""
    out, position = [0], 0
    for ch in text:
        position += 2 if ord(ch) > 0xFFFF else 1
        out.append(position)
    return out


def to_utf16(f: Finding, offsets: list[int], title: str, source: str) -> dict:
    def at(i: int | None) -> int | None:
        return None if i is None else offsets[i]

    data = asdict(f)
    data["start"], data["end"] = at(f.start), at(f.end)
    for e in data["evidence"]:
        e["start"], e["end"], e["head_start"], e["head_end"] = (
            at(e["start"]), at(e["end"]), at(e["head_start"]), at(e["head_end"]))
    for e in data["edits"]:
        e["start"], e["end"] = at(e["start"]), at(e["end"])
    data["title"], data["source"] = title, source
    return data


class Service:
    """Owns the checkers. Parsing isn't thread-safe, so one check runs at a time."""

    def __init__(self, model: str):
        self.checker = Checker(model)
        self._quality = None
        self._quality_error: str | None = None
        self._lock = threading.Lock()

    def quality(self):
        if self._quality is None and self._quality_error is None:
            try:
                from .. import quality
                self._quality = (quality, quality.QualityChecker(self.checker.nlp))
            except ModuleNotFoundError as e:
                self._quality_error = f"Phrasing suggestions need extra packages ({e.name} is missing). " \
                                      "Run: uv sync --extra quality"
            except OSError as e:
                self._quality_error = f"The phrasing model couldn't be loaded: {e}"
        return self._quality

    def check(self, text: str, with_quality: bool) -> dict:
        with self._lock:
            rules = self.checker.check(text)
            titles = {r.id: r.title for r in RULES.values()}
            sources = dict.fromkeys(RULES, "rule")
            findings, error = rules, None
            if with_quality:
                loaded = self.quality()
                if loaded:
                    module, scorer = loaded
                    findings = module.merge(rules, scorer.check(text))
                    titles |= {r.id: r.title for r in module.SIGNALS.values()}
                    sources |= dict.fromkeys(module.SIGNALS, "model")
                else:
                    error = self._quality_error
        offsets = utf16_offsets(text)
        return {
            "findings": [to_utf16(f, offsets, titles[f.rule_id], sources[f.rule_id]) for f in findings],
            "quality_error": error,
        }


class Handler(SimpleHTTPRequestHandler):
    service: Service

    def log_message(self, format: str, *args) -> None:  # quiet: requests carry private text
        pass

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    def do_POST(self) -> None:
        if self.path != "/api/check":
            self._json(HTTPStatus.NOT_FOUND, {"error": "No such endpoint."})
            return
        # Browsers send a cross-site form post without asking; refuse anything not from this page.
        # A local Host also stops DNS rebinding (another site's name pointed at 127.0.0.1).
        origin = self.headers.get("Origin")
        host = self.headers.get("Host", "")
        local = host.rsplit(":", 1)[0] in LOCAL_HOSTS
        if not local or (origin is not None and origin.split("://", 1)[-1] != host):
            self._json(HTTPStatus.FORBIDDEN, {"error": "Requests must come from the editor page."})
            return
        if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
            self._json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"error": "Send JSON."})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = -1
        if not 0 < length <= MAX_TEXT * 4 + 1000:
            self._json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "The text is too long to check (1 million characters at most)."})
            return
        try:
            body = json.loads(self.rfile.read(length))
            text, version, with_quality = body["text"], body["version"], bool(body.get("quality"))
            if not isinstance(text, str) or not isinstance(version, int):
                raise TypeError
        except (ValueError, KeyError, TypeError):
            self._json(HTTPStatus.BAD_REQUEST, {"error": "Expected {\"text\": string, \"version\": integer}."})
            return
        if len(text) > MAX_TEXT:
            self._json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "The text is too long to check (1 million characters at most)."})
            return
        self._json(HTTPStatus.OK, {"version": version, **self.service.check(text, with_quality)})

    def _json(self, status: HTTPStatus, data: dict) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class Server(ThreadingHTTPServer):
    # On Windows, SO_REUSEADDR lets a second server bind a port that is already in use, and
    # requests then go to either one. Claim the port exclusively so a second start fails clearly.
    allow_reuse_address = sys.platform != "win32"

    def server_bind(self) -> None:
        if sys.platform == "win32":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def make_server(model: str, port: int = 8765) -> ThreadingHTTPServer:
    static = Path(str(files(__package__).joinpath("static")))
    handler = type("BoundHandler", (Handler,), {"service": Service(model)})
    return Server(("127.0.0.1", port), partial(handler, directory=str(static)))


def serve(model: str, port: int, open_browser: bool = True) -> None:
    server = make_server(model, port)
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"Editor running at {url}  (Ctrl+C to stop)", flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
