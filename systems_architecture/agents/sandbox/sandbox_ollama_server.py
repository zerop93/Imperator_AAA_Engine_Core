"""Sandbox stand-in for a local Ollama server (ai_qa_lane's dependency).

Unlike the Blender/Unreal fakes, this isn't spawned per-call -- it's a
small persistent HTTP server you start once, in its own terminal, before
running the pipeline with --sandbox. It always returns {"pass": true,
"issues": []}, since there's no real rendered image for a fake server to
meaningfully judge.

Usage:
    python sandbox_ollama_server.py
    (leave it running in that terminal)

    # in another terminal:
    python blender_ticket_pipeline.py --sandbox --manifest manifest.json
"""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, HTTPServer

PORT = 11500


class Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", 0))
        self.rfile.read(length)  # drain the request body -- content doesn't matter, always "pass"

        model_response = json.dumps({"pass": True, "issues": []})
        body = json.dumps({"response": model_response}).encode("utf-8")

        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args) -> None:
        pass


if __name__ == "__main__":
    print(f"[sandbox] fake Ollama server listening on http://localhost:{PORT}/api/generate")
    print("[sandbox] leave this running; use --sandbox on the pipeline in another terminal")
    HTTPServer(("localhost", PORT), Handler).serve_forever()
