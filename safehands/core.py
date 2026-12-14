"""SafeHands core: policy tiers, out-of-band approvals, undo journal, hash-chained audit log."""
import hashlib
import json
import os
import shutil
import sqlite3
import time
from pathlib import Path

HOME = Path(os.environ.get("SAFEHANDS_HOME", Path.home() / ".safehands"))
HOME.mkdir(parents=True, exist_ok=True)
POLICY_FILE = HOME / "policy.json"
AUDIT_FILE = HOME / "audit.jsonl"
DB_FILE = HOME / "state.db"

DEFAULT_POLICY = {
    "dry_run": True,                      # mutating tools only log what they WOULD do
    "auto_roots": ["~/Downloads"],        # agent may act here freely
    "ask_roots": ["~/Documents", "~/Desktop"],  # every access needs your approval
    "max_actions_per_hour": 50,
    "approval_ttl_seconds": 600,
}


def load_policy() -> dict:
    if not POLICY_FILE.exists():
        POLICY_FILE.write_text(json.dumps(DEFAULT_POLICY, indent=2))
    try:
        user = json.loads(POLICY_FILE.read_text())
    except ValueError as e:
        raise RuntimeError(
            f"Policy file is not valid JSON ({POLICY_FILE}): {e}. "
            "On Windows write paths with forward slashes (D:/Downloads) "
            "or doubled backslashes (D:\\\\Downloads)."
        ) from None
    return {**DEFAULT_POLICY, **user}


def _db():
    c = sqlite3.connect(DB_FILE)
    c.executescript(
        """
        create table if not exists approvals(
            id integer primary key, fp text, summary text, status text, created real);
        create table if not exists journal(
            id integer primary key, ts real, op text, data text, undone integer default 0);
        create table if not exists actions(ts real);
        """
    )
    return c


# ---------- path policy ----------
def _inside(p: Path, root: Path) -> bool:
    return p == root or root in p.parents


def classify(path: str):
    """Return (level, resolved_path). Resolving symlinks defeats '../' and link tricks.
    The most restrictive match wins; anything unlisted is denied."""
    p = Path(path).expanduser().resolve()
    pol = load_policy()
    for r in pol["ask_roots"]:
        if _inside(p, Path(r).expanduser().resolve()):
            return "ask", p
    for r in pol["auto_roots"]:
        if _inside(p, Path(r).expanduser().resolve()):
            return "auto", p
    return "deny", p


# ---------- tamper-evident audit log ----------
def _hash(rec: dict) -> str:
    return hashlib.sha256(json.dumps(rec, sort_keys=True).encode()).hexdigest()


def audit(event: dict) -> None:
    prev = "0" * 64
    if AUDIT_FILE.exists():
        lines = AUDIT_FILE.read_text().splitlines()
        if lines:
            prev = json.loads(lines[-1])["hash"]
    rec = {"ts": round(time.time(), 3), **event, "prev": prev}
    rec["hash"] = _hash(rec)
    with AUDIT_FILE.open("a") as f:
        f.write(json.dumps(rec) + "\n")


def verify_audit():
    """Return (ok, first_bad_line). Any edit, deletion or reordering breaks the chain."""
    prev = "0" * 64
    lines = AUDIT_FILE.read_text().splitlines() if AUDIT_FILE.exists() else []
    for n, line in enumerate(lines, 1):
        rec = json.loads(line)
        h = rec.pop("hash")
        if rec["prev"] != prev or _hash(rec) != h:
            return False, n
        prev = h
    return True, None


# ---------- approvals (the agent can never approve itself) ----------
def _fp(tool: str, args: dict) -> str:
    return hashlib.sha256(json.dumps([tool, args], sort_keys=True).encode()).hexdigest()


def check_approval(tool: str, args: dict, summary: str):
    """Approvals are bound to the exact tool+args and are single-use."""
    fp, now = _fp(tool, args), time.time()
    ttl = load_policy()["approval_ttl_seconds"]
    with _db() as c:
        row = c.execute(
            "select id,status,created from approvals where fp=? "
            "and status in ('pending','approved','denied') order by id desc limit 1",
            (fp,),
        ).fetchone()
        if row and now - row[2] <= ttl:
            if row[1] == "approved":
                c.execute("update approvals set status='used' where id=?", (row[0],))
                return "approved", row[0]
            return row[1], row[0]
        cur = c.execute(
            "insert into approvals(fp,summary,status,created) values(?,?,?,?)",
            (fp, summary, "pending", now),
        )
        return "pending", cur.lastrowid


def set_approval(approval_id: int, status: str) -> bool:
    with _db() as c:
        cur = c.execute(
            "update approvals set status=? where id=? and status='pending'",
            (status, approval_id),
        )
    if cur.rowcount:
        audit({"tool": "cli", "decision": status, "approval_id": approval_id})
    return bool(cur.rowcount)


def list_pending():
    with _db() as c:
        return c.execute(
            "select id,summary,created from approvals where status='pending' order by id"
        ).fetchall()


# ---------- rate limit ----------
def _rate_ok() -> bool:
    limit = load_policy()["max_actions_per_hour"]
    with _db() as c:
        n = c.execute("select count(*) from actions where ts>?", (time.time() - 3600,)).fetchone()[0]
        if n >= limit:
            return False
        c.execute("insert into actions values(?)", (time.time(),))
    return True


# ---------- the gate every tool passes through ----------
def gate(tool: str, args: dict, paths: list, mutating: bool = False):
    """Return (verdict, message). verdict is 'go', 'stop' or 'dry'."""
    # Dry-run moves change nothing, so they do not use up the hourly limit.
    dry = mutating and load_policy()["dry_run"]
    if not dry and not _rate_ok():
        audit({"tool": tool, "args": args, "decision": "rate_limited"})
        return "stop", "Rate limit reached. Try again later."
    needs_ask = False
    for p in paths:
        level, _ = classify(p)
        if level == "deny":
            audit({"tool": tool, "args": args, "decision": "denied_outside_policy"})
            return "stop", f"Denied: '{p}' is outside the folders this server may touch."
        if level == "ask":
            needs_ask = True
    if needs_ask:
        status, aid = check_approval(tool, args, f"{tool} {json.dumps(args)}")
        if status == "pending":
            audit({"tool": tool, "args": args, "decision": "approval_requested", "approval_id": aid})
            return "stop", (
                f"APPROVAL REQUIRED (id {aid}). Ask the user to approve it (dashboard Approvals tab, "
                f"or 'python cli.py approve {aid}'), then repeat this exact same call."
            )
        if status == "denied":
            audit({"tool": tool, "args": args, "decision": "user_denied", "approval_id": aid})
            return "stop", "The user denied this action. Do not retry."
    if dry:
        audit({"tool": tool, "args": args, "decision": "dry_run"})
        return "dry", f"DRY RUN: would run {tool} {json.dumps(args)}. Nothing was changed."
    audit({"tool": tool, "args": args, "decision": "executed"})
    return "go", ""


# ---------- reversible file moves ----------
def resolve_dest(src: str, dst: str) -> Path:
    s, d = Path(src).expanduser().resolve(), Path(dst).expanduser().resolve()
    return d / s.name if d.is_dir() else d


def do_move(src: str, dst: Path) -> str:
    s = Path(src).expanduser().resolve()
    if not s.exists():
        return f"Source not found: {s}"
    if dst.exists():
        return f"Refused: destination already exists ({dst}). Nothing overwritten."
    try:  # a locked/open file must not crash the whole run
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(s), str(dst))
    except OSError as e:
        audit({"tool": "move_file", "decision": "failed", "src": str(s), "error": str(e)[:200]})
        return f"Failed (file left where it was): {e}"
    with _db() as c:
        c.execute(
            "insert into journal(ts,op,data) values(?,?,?)",
            (time.time(), "move", json.dumps({"src": str(s), "dst": str(dst)})),
        )
    return f"Moved {s} -> {dst}"


def undo_last() -> str:
    with _db() as c:
        row = c.execute(
            "select id,data from journal where undone=0 order by id desc limit 1"
        ).fetchone()
        if not row:
            return "Nothing to undo."
        d = json.loads(row[1])
        src, dst = Path(d["src"]), Path(d["dst"])
        if not dst.exists() or src.exists():
            return f"Cannot undo safely: {dst} missing or {src} already exists."
        src.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(dst), str(src))
        c.execute("update journal set undone=1 where id=?", (row[0],))
    audit({"tool": "undo", "decision": "executed", "src": str(src), "dst": str(dst)})
    return f"Undone: moved {dst} back to {src}"
