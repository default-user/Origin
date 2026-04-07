#!/usr/bin/env python3
"""
REPL Proxy Server
=================

An HTTP server that acts as a proxy to the ORIGIN REPL, allowing external
agents and tools to interact with the REPL programmatically via JSON over HTTP.

Usage:
    python repl_proxy_server.py [--host HOST] [--port PORT]

API:
    POST /execute    Execute any REPL command
    POST /query      Shorthand for 'ask <question>'
    GET  /status     Get REPL state and metadata
    GET  /commands   List available REPL commands

Attribution: Ande + Kai (OI) + Whānau (OIs)
"""

import io
import json
import sys
import argparse
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

# Ensure the REPL module is importable
sys.path.insert(0, str(Path(__file__).parent))
from repl import OriginREPL


class ReplProxy:
    """
    Wraps OriginREPL for programmatic access.

    Captures stdout from REPL command handlers and returns it as a string,
    enabling a clean request/response interface over the underlying REPL.
    """

    def __init__(self):
        self.repl = OriginREPL()

    def execute(self, command: str) -> dict[str, Any]:
        """
        Execute a REPL command and capture its output.

        Args:
            command: Any valid REPL command (e.g. 'help', 'ask What is MCL?')

        Returns:
            dict with keys: output, state, meta_depth, kati_stopped, iterations
        """
        buf = io.StringIO()
        with redirect_stdout(buf):
            try:
                self.repl._execute(command)
            except SystemExit:
                pass

        return {
            "output": buf.getvalue().strip(),
            "state": self.repl.oi.state.name,
            "meta_depth": self.repl.oi.meta.depth,
            "kati_stopped": self.repl.oi.kati.stopped,
            "iterations": self.repl.oi.kati.current_iterations,
        }

    def status(self) -> dict[str, Any]:
        """Return current REPL state information."""
        oi = self.repl.oi
        return {
            "state": oi.state.name,
            "meta_depth": oi.meta.depth,
            "kati_stopped": oi.kati.stopped,
            "kati_stop_reason": oi.kati.stop_reason,
            "iterations": oi.kati.current_iterations,
            "max_iterations": oi.kati.max_iterations,
            "history_length": len(oi.history),
            "concepts_loaded": len(self.repl.knowledge.packs),
            "observations": oi.meta.observations[-5:],
            "decisions": oi.meta.decisions[-5:],
        }

    def commands(self) -> list[str]:
        """List available REPL commands."""
        return [
            "help", "about", "learn",
            "teach <arch>  (mcl|kati|medusa|cif|qed|holodeck|fractal)",
            "atlas",
            "show <C0001>",
            "graph <C0001>",
            "search <query>",
            "tiers",
            "ask <question>",
            "5w1h <C0001>",
            "introspect",
            "reflect",
            "status",
            "stop",
            "reset",
            "q / quit / exit",
        ]


# Module-level proxy instance (shared across requests)
_proxy = ReplProxy()


class ReplProxyHandler(BaseHTTPRequestHandler):
    """HTTP request handler that routes requests to the REPL proxy."""

    def log_message(self, fmt: str, *args):
        """Override to write to stderr with a cleaner format."""
        print(f"[proxy] {self.address_string()} {fmt % args}", file=sys.stderr)

    # ------------------------------------------------------------------ #
    # Routing                                                              #
    # ------------------------------------------------------------------ #

    def do_GET(self):
        if self.path == "/status":
            self._respond(200, _proxy.status())
        elif self.path == "/commands":
            self._respond(200, {"commands": _proxy.commands()})
        elif self.path == "/":
            self._respond(200, {
                "name": "ORIGIN REPL Proxy Server",
                "version": "1.0.0",
                "endpoints": {
                    "POST /execute": "Execute a REPL command",
                    "POST /query": "Ask a question (shorthand for 'ask <question>')",
                    "GET /status": "Get REPL state",
                    "GET /commands": "List available commands",
                },
            })
        else:
            self._respond(404, {"error": f"Not found: {self.path}"})

    def do_POST(self):
        body = self._read_body()
        if body is None:
            return

        if self.path == "/execute":
            self._handle_execute(body)
        elif self.path == "/query":
            self._handle_query(body)
        else:
            self._respond(404, {"error": f"Not found: {self.path}"})

    # ------------------------------------------------------------------ #
    # Handlers                                                             #
    # ------------------------------------------------------------------ #

    def _handle_execute(self, body: dict):
        command = body.get("command", "").strip()
        if not command:
            self._respond(400, {"error": "Missing 'command' field"})
            return
        result = _proxy.execute(command)
        self._respond(200, result)

    def _handle_query(self, body: dict):
        question = body.get("question", "").strip()
        if not question:
            self._respond(400, {"error": "Missing 'question' field"})
            return
        result = _proxy.execute(f"ask {question}")
        self._respond(200, result)

    # ------------------------------------------------------------------ #
    # Helpers                                                              #
    # ------------------------------------------------------------------ #

    def _read_body(self) -> dict | None:
        """Read and parse the JSON request body."""
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length) if length else b"{}"
        try:
            return json.loads(raw)
        except json.JSONDecodeError as exc:
            self._respond(400, {"error": f"Invalid JSON: {exc}"})
            return None

    def _respond(self, status: int, data: dict):
        """Write a JSON response."""
        payload = json.dumps(data, indent=2).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


# --------------------------------------------------------------------------- #
# Entry point                                                                   #
# --------------------------------------------------------------------------- #

def main():
    parser = argparse.ArgumentParser(
        description="ORIGIN REPL Proxy Server — HTTP interface to the ORIGIN REPL"
    )
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=7771, help="Port (default: 7771)")
    args = parser.parse_args()

    server = HTTPServer((args.host, args.port), ReplProxyHandler)
    print(f"ORIGIN REPL Proxy Server listening on http://{args.host}:{args.port}")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[Kāti: server halted]")
        server.server_close()


if __name__ == "__main__":
    main()
