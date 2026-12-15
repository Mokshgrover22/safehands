"""Run: python tests_agent.py  (fake home folder + fake Ollama; touches none of your real files)"""
import json
import os
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

tmp = Path(tempfile.mkdtemp())
env = {**os.environ, "HOME": str(tmp), "USERPROFILE": str(tmp), "SAFEHANDS_HOME": str(tmp / ".sh")}
dl = tmp / "Downloads"
dl.mkdir()
for n in ["a.jpg", "b.pdf", "c.zip", "weird.xyz", "notes", "movie.mp4", "nb.ipynb", "file.crdownload", ".hidden"]:
    (dl / n).write_text("x")
(dl / "old").mkdir()
(dl / "old" / "keep.txt").write_text("x")


class FakeOllama(BaseHTTPRequestHandler):  # answers like a sloppy small model
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        reply = {"weird.xyz": "Code", "notes": "TotallyMadeUpFolder"}
        body = json.dumps({"message": {"content": json.dumps(reply)}}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


srv = HTTPServer(("127.0.0.1", 0), FakeOllama)
threading.Thread(target=srv.serve_forever, daemon=True).start()
host = f"http://127.0.0.1:{srv.server_port}"
here = Path(__file__).parent
passed = 0


def check(name, cond):
    global passed
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        sys.exit(1)
    passed += 1


def agent(*extra):
    return subprocess.run([sys.executable, str(here / "agent.py"), "--host", host, *extra],
                          env=env, capture_output=True, text=True, timeout=120)


# 1. dry run (the default) changes nothing
out = agent().stdout
check("starts in dry run", "DRY RUN" in out)
check("dry run moves nothing", (dl / "a.jpg").exists() and not (dl / "Images").exists())
out = agent("--no-model", "--list-limit", "3").stdout
check("agent warns when the folder listing is cut short", "WARNING" in out and "NOT considered" in out)

# 2. go live
policy = tmp / ".sh" / "policy.json"
pol = json.loads(policy.read_text())
pol["dry_run"] = False
policy.write_text(json.dumps(pol))
out = agent().stdout
check("images sorted by rule", (dl / "Images" / "a.jpg").exists())
check("documents sorted by rule", (dl / "Documents" / "b.pdf").exists())
check("archives + videos sorted", (dl / "Archives" / "c.zip").exists() and (dl / "Videos" / "movie.mp4").exists())
check("model sorted unknown file", (dl / "Code" / "weird.xyz").exists())
check("invented folder rejected -> Other", (dl / "Other" / "notes").exists())
check("notebook sorted by new rule", (dl / "Code" / "nb.ipynb").exists())
check("in-progress download untouched", (dl / "file.crdownload").exists())
check("hidden file untouched", (dl / ".hidden").exists())
check("sub-folders untouched", (dl / "old" / "keep.txt").exists())

# 3. undo and re-run safety
subprocess.run([sys.executable, str(here / "cli.py"), "undo"], env=env, capture_output=True, text=True)
check("undo restores the last move", sum((dl / n).exists() for n in ["a.jpg", "b.pdf", "c.zip", "weird.xyz", "notes", "movie.mp4"]) == 1)
out = subprocess.run([sys.executable, str(here / "cli.py"), "undo", "--all"], env=env, capture_output=True, text=True).stdout
check("undo --all restores every file", all((dl / n).exists() for n in ["a.jpg", "b.pdf", "c.zip", "weird.xyz", "notes", "movie.mp4", "nb.ipynb"]) and "Undone" in out)
out = subprocess.run([sys.executable, str(here / "agent.py"), "--host", host, "--only-unknown", "--max-moves", "5"],
                     env=env, capture_output=True, text=True, timeout=120).stdout
check("--only-unknown moves just the model's files",
      (dl / "Code" / "weird.xyz").exists() and (dl / "Other" / "notes").exists() and (dl / "a.jpg").exists() and "[model]" in out)
subprocess.run([sys.executable, str(here / "cli.py"), "undo", "--all"], env=env, capture_output=True, text=True)
check("audit log still intact", "intact" in subprocess.run([sys.executable, str(here / "cli.py"), "verify"], env=env, capture_output=True, text=True).stdout)

# 4. model down -> agent survives, leaves unknown files alone
srv.shutdown()
srv.server_close()  # port closed, like Ollama not running
(dl / "mystery.zzz").write_text("x")
out = agent().stdout
check("survives model being offline", "model unavailable" in out and (dl / "mystery.zzz").exists())

# 5. outside the allowed folders -> blocked
res = subprocess.run([sys.executable, str(here / "agent.py"), "--folder", str(tmp), "--no-model"],
                     env=env, capture_output=True, text=True, timeout=120)
check("refuses a folder outside policy", "Denied" in res.stdout)

# 6. broken policy -> clear stop message, NOT a fake "0 files found"
(tmp / ".sh" / "policy.json").write_text('{"auto_roots": ["D:\\Downloads"]}')
res = subprocess.run([sys.executable, str(here / "agent.py"), "--no-model"], env=env, capture_output=True, text=True, timeout=120)
check("broken policy stops the agent clearly", "Agent stopped" in res.stdout and "Found" not in res.stdout and res.returncode == 1)

print(f"\nAll {passed} agent checks passed.")
