"""SafeHands agent: tidies your Downloads folder by calling SafeHands tools over MCP.

Python sorts the obvious files by extension. A local Ollama model only sees the leftover
file NAMES (never contents), and its answers are validated. Every move goes through the
SafeHands server, so folder rules, dry-run, rate limits and undo all apply.

Run:  python agent.py            (starts in dry-run: nothing moves until you run 'python cli.py live')
"""
import argparse
import asyncio
import json
import os
import sys
import urllib.request
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

CATEGORIES = {
    "Images": {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".svg", ".heic", ".avif", ".ico", ".tiff", ".eps"},
    "Videos": {".mp4", ".mkv", ".mov", ".avi", ".webm"},
    "Audio": {".mp3", ".wav", ".flac", ".m4a", ".ogg"},
    "Documents": {".pdf", ".doc", ".docx", ".txt", ".ppt", ".pptx", ".xls", ".xlsx", ".csv", ".odt", ".odp", ".rtf", ".md", ".epub"},
    "Archives": {".zip", ".rar", ".7z", ".tar", ".gz"},
    "Installers": {".exe", ".msi", ".dmg", ".pkg", ".apk", ".jar", ".iso"},
    "Code": {".py", ".js", ".ts", ".html", ".css", ".json", ".java", ".c", ".cpp", ".ipynb", ".sh", ".ps1", ".bat"},
}
FOLDERS = list(CATEGORIES) + ["Other"]
EXT_TO_FOLDER = {ext: cat for cat, exts in CATEGORIES.items() for ext in exts}
SKIP_EXT = {".crdownload", ".part", ".tmp", ".partial", ".download"}  # downloads still in progress
SKIP_NAMES = {"desktop.ini", "thumbs.db"}
STOP_PREFIXES = ("Denied", "APPROVAL REQUIRED", "Rate limit", "The user denied")


def ask_model(host: str, model: str, names: list) -> dict:
    """Ask the local model to sort file names. Returns {name: folder}, validated."""
    prompt = (
        f"Sort these file names into one of these folders: {', '.join(FOLDERS)}.\n"
        "Reply ONLY with a JSON object mapping each file name, exactly as written, to one folder.\n"
        "File names:\n" + "\n".join(names)
    )
    body = json.dumps({
        "model": model, "stream": False, "format": "json", "options": {"temperature": 0},
        "messages": [{"role": "user", "content": prompt}],
    }).encode()
    req = urllib.request.Request(host.rstrip("/") + "/api/chat", body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        data = json.loads(json.load(r)["message"]["content"])
    data = data if isinstance(data, dict) else {}
    # Never trust the model: unknown or invented folders become "Other".
    return {n: (data.get(n) if data.get(n) in FOLDERS else "Other") for n in names}


def plan(names: list, args) -> list:
    """Return [(name, folder, how)] for files worth moving."""
    todo, leftovers = [], []
    for n in names:
        ext = Path(n).suffix.lower()
        if n.startswith(".") or n.lower() in SKIP_NAMES or ext in SKIP_EXT:
            continue
        if ext in EXT_TO_FOLDER:
            if not args.only_unknown:
                todo.append((n, EXT_TO_FOLDER[ext], "rule"))
        else:
            leftovers.append(n)
    if leftovers and not args.no_model:
        # Only ask the model about as many files as this run can actually move.
        room = max(args.max_moves - len(todo), 0)
        batch, later = leftovers[:room], leftovers[room:]
        try:
            for i in range(0, len(batch), 10):
                chunk = batch[i:i + 10]
                print(f"  asking the model about {len(chunk)} file name(s)... (slow on a CPU)", flush=True)
                for n, f in ask_model(args.host, args.model, chunk).items():
                    todo.append((n, f, "model"))
        except Exception as e:  # Ollama not running, too slow, bad JSON...
            print(f"(model unavailable: {type(e).__name__}; leaving {len(batch)} unknown file(s) alone)")
        if later:
            print(f"  {len(later)} more file(s) with no rule are left for a later run (move cap reached)")
    elif leftovers:
        shown = ", ".join(leftovers[:8])
        print(f"  {len(leftovers)} file(s) have no rule and the model is off, e.g.: {shown}")
    return todo


async def run(args) -> int:
    server = StdioServerParameters(
        command=sys.executable, args=[str(Path(__file__).with_name("server.py"))], env=os.environ.copy()
    )
    async with stdio_client(server) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()

            async def call(name, **kw):
                res = await s.call_tool(name, kw)
                text = "".join(getattr(c, "text", "") for c in res.content)
                if getattr(res, "is_error", False) or getattr(res, "isError", False):  # mcp 2.x / 1.x
                    raise RuntimeError(text or f"tool {name} failed")
                return text

            try:
                dry = json.loads(await call("policy_summary")).get("dry_run", True)
            except ValueError:
                dry = True
            except RuntimeError as e:
                print(f"Agent stopped: {e}")
                return 1
            print(f"Mode: {'DRY RUN (nothing will move)' if dry else 'LIVE'} | folder: {args.folder}")

            try:
                listing = await call("list_files", folder=args.folder, limit=args.list_limit)
            except RuntimeError as e:
                print(f"Agent stopped: {e}")
                return 1
            if listing.startswith(STOP_PREFIXES) or listing.startswith("Not a folder"):
                print(listing)
                return 1
            names = [ln.split("\t")[0] for ln in listing.splitlines() if ln and "\t" in ln and not ln.startswith("[dir] ")]
            print(f"Found {len(names)} file(s).")
            if "more entries not shown" in listing:
                print("WARNING: the folder has more entries than --list-limit; some files were NOT considered.")

            todo = plan(names, args)[: args.max_moves]
            moved = handled = 0
            for name, folder, how in todo:
                try:
                    out = await call(
                        "move_file",
                        source=f"{args.folder}/{name}",
                        destination=f"{args.folder}/{folder}/{name}",
                    )
                except RuntimeError as e:
                    print(f"Agent stopped: {e}")
                    return 1
                first = out.splitlines()[0] if out else ""
                note = ("would move (dry run)" if first.startswith("DRY RUN")
                        else "moved" if first.startswith("Moved") else first[:90])
                print(f"  [{how}] {name} -> {folder}: {note}")
                if out.startswith(STOP_PREFIXES):
                    print("Stopping early: SafeHands blocked this action.")
                    break
                handled += 1
                moved += out.startswith("Moved")
            note = "" if handled == len(todo) else f" STOPPED EARLY: only {handled} of {len(todo)} were handled."
            print(f"Done. {moved} moved, {len(todo)} planned.{note} Review everything in the dashboard.")
            return 0 if handled == len(todo) else 1


def main():
    ap = argparse.ArgumentParser(description="SafeHands Downloads organizer agent")
    ap.add_argument("--folder", default="~/Downloads")
    ap.add_argument("--model", default="qwen2.5:3b")
    ap.add_argument("--host", default="http://localhost:11434")
    ap.add_argument("--no-model", action="store_true", help="rules only, never call the model")
    ap.add_argument("--max-moves", type=int, default=30, help="cap per run")
    ap.add_argument("--list-limit", type=int, default=20000, help="max folder entries to read")
    ap.add_argument("--only-unknown", action="store_true", help="only handle files that have no rule (test the model)")
    args = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")  # odd file names on Windows consoles
    sys.exit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
