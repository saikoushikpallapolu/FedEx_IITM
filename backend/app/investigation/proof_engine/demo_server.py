from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .engine import run_proof_engine


EXAMPLE_DIR = Path(__file__).with_name("examples")


def generate_report() -> dict:
    data = json.loads((EXAMPLE_DIR / "sample_input.json").read_text(encoding="utf-8"))
    report = run_proof_engine(
        data["incident"],
        data["evidence"],
        data["hypotheses"],
        data["dependency_graph"],
        verification_options=data["verification_options"],
    )
    return report.model_dump(mode="json")


class DemoHandler(BaseHTTPRequestHandler):
    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path == "/health":
            self._send(200, b'{"status":"ok"}', "application/json")
            return
        if self.path == "/report":
            body = json.dumps(generate_report(), indent=2).encode("utf-8")
            self._send(200, body, "application/json")
            return
        if self.path in {"/", "/demo"}:
            report = generate_report()
            html = (
                "<!doctype html><html><head><meta charset='utf-8'>"
                "<title>Relay Proof Engine Demo</title>"
                "<style>body{font-family:system-ui;max-width:900px;margin:40px auto;padding:0 20px}"
                "pre{background:#111;color:#eee;padding:20px;border-radius:8px;overflow:auto}"
                ".ok{color:#087f5b}</style></head><body>"
                "<h1>Relay Evidence &amp; Verification Engine</h1>"
                "<p class='ok'>Synthetic offline demo running</p>"
                "<p><a href='/report'>View JSON report</a> | <a href='/health'>Health check</a></p>"
                "<pre>" + json.dumps(report, indent=2).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;") +
                "</pre></body></html>"
            ).encode("utf-8")
            self._send(200, html, "text/html; charset=utf-8")
            return
        self._send(404, b'{"error":"not found"}', "application/json")

    def do_HEAD(self) -> None:
        if self.path in {"/", "/demo"}:
            body = b""
            self._send(200, body, "text/html; charset=utf-8")
        elif self.path == "/health":
            self._send(200, b"", "application/json")
        elif self.path == "/report":
            self._send(200, b"", "application/json")
        else:
            self._send(404, b"", "application/json")

    def log_message(self, format: str, *args: object) -> None:
        return


def main() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 8000), DemoHandler)
    print("Relay Proof Engine demo: http://127.0.0.1:8000")
    server.serve_forever()


if __name__ == "__main__":
    main()
