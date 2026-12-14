"""SafeHands dashboard: a local web UI for YOU (the human). The AI agent cannot reach it.
Run:  python dashboard.py     (opens your browser; stop with Ctrl+C)"""
import hmac
import json
import secrets
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import core
import tools

PORT = 8765
TOKEN = secrets.token_urlsafe(24)          # new random token every time you start it
HTML = Path(__file__).with_name("dashboard.html")  # edit this file to change the look
ALLOWED_HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}


def state() -> dict:
    lines = core.AUDIT_FILE.read_text().splitlines()[-40:] if core.AUDIT_FILE.exists() else []
    ok, bad = core.verify_audit()
    return {
        "policy": core.load_policy(),
        "pending": [{"id": i, "summary": s, "ts": t} for i, s, t in core.list_pending()],
        "audit": [json.loads(x) for x in reversed(lines)],
        "audit_ok": ok,
        "audit_bad_line": bad,
    }


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # keep the terminal quiet
        pass

    def _origin_ok(self) -> bool:
        # Blocks DNS-rebinding and other websites from talking to this server.
        if self.headers.get("Host") not in ALLOWED_HOSTS:
            return False
        origin = self.headers.get("Origin")
        return not origin or origin.replace("http://", "") in ALLOWED_HOSTS

    def _authed(self) -> bool:
        return hmac.compare_digest(self.headers.get("X-Token", ""), TOKEN)

    def _send(self, code: int, body, ctype: str = "application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'",
        )
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if not self._origin_ok():
            return self._send(403, {"error": "forbidden host"})
        route = self.path.split("?")[0]
        if route == "/":
            return self._send(200, HTML.read_bytes(), "text/html; charset=utf-8")
        if route == "/api/tools":
            if not self._authed():
                return self._send(403, {"error": "bad token"})
            return self._send(200, {"tools": tools.describe()})
        if route == "/api/state":
            if not self._authed():
                return self._send(403, {"error": "bad token"})
            return self._send(200, state())
        self._send(404, {"error": "not found"})

    def do_POST(self):
        if not self._origin_ok() or not self._authed():
            return self._send(403, {"error": "forbidden"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        except ValueError:
            return self._send(400, {"error": "bad json"})
        route = self.path
        if route in ("/api/approve", "/api/deny"):
            status = "approved" if route.endswith("approve") else "denied"
            done = core.set_approval(int(body.get("id", -1)), status)
            return self._send(200, {"message": "Done." if done else "No such pending request."})
        if route == "/api/tools/call":
            try:
                result = tools.call(str(body.get("name", "")), dict(body.get("arguments") or {}))
                return self._send(200, {"result": result})
            except KeyError:
                return self._send(404, {"error": "Unknown tool."})
            except TypeError as e:
                return self._send(400, {"error": f"Bad arguments: {e}"})
            except Exception as e:  # show the human what went wrong
                return self._send(500, {"error": f"{type(e).__name__}: {e}"})
        if route == "/api/undo":
            return self._send(200, {"message": core.undo_last()})
        if route == "/api/mode":
            pol = core.load_policy()
            pol["dry_run"] = bool(body.get("dry_run", True))
            core.POLICY_FILE.write_text(json.dumps(pol, indent=2))
            return self._send(200, {"message": f"dry_run = {pol['dry_run']}"})
        self._send(404, {"error": "not found"})


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)  # localhost only, never 0.0.0.0
    url = f"http://127.0.0.1:{PORT}/?t={TOKEN}"
    print(f"SafeHands dashboard: {url}\nKeep this link private. Ctrl+C to stop.")
    webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
