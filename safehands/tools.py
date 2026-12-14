"""SafeHands tools: plain functions shared by the MCP server and the dashboard.
Every file tool passes through core.gate(), so policy and approvals apply everywhere."""
import inspect
import shutil
from pathlib import Path

import core


def policy_summary() -> dict:
    """Show what this server may touch and whether it is in dry-run mode. Call this first."""
    p = core.load_policy()
    return {
        "dry_run": p["dry_run"],
        "free_folders": p["auto_roots"],
        "approval_required_folders": p["ask_roots"],
        "note": "Anything else is denied. Approvals are given by the user out-of-band.",
    }


def get_disk_usage(path: str = "~") -> dict:
    """Return total/used/free disk space in GB for the drive containing a path."""
    u = shutil.disk_usage(Path(path).expanduser())
    core.audit({"tool": "get_disk_usage", "decision": "executed"})
    gb = 1024 ** 3
    return {"total_gb": round(u.total / gb, 1), "used_gb": round(u.used / gb, 1),
            "free_gb": round(u.free / gb, 1)}


def list_files(folder: str, limit: int = 200) -> str:
    """List file names and sizes in an allowed folder."""
    verdict, msg = core.gate("list_files", {"folder": folder}, [folder])
    if verdict != "go":
        return msg
    p = Path(folder).expanduser().resolve()
    if not p.is_dir():
        return f"Not a folder: {p}"
    entries = sorted(p.iterdir())
    rows = []
    for item in entries[:limit]:
        size = item.stat().st_size if item.is_file() else "-"
        rows.append(f"{'[dir] ' if item.is_dir() else ''}{item.name}\t{size}")
    if len(entries) > limit:  # never truncate silently
        rows.append(f"... {len(entries) - limit} more entries not shown (limit={limit})")
    return "\n".join(rows) or "(empty)"


def read_file(path: str, max_chars: int = 20000) -> str:
    """Read a text file from an allowed folder (documents need user approval)."""
    verdict, msg = core.gate("read_file", {"path": path, "max_chars": max_chars}, [path])
    if verdict != "go":
        return msg
    p = Path(path).expanduser().resolve()
    if not p.is_file():
        return f"Not a file: {p}"
    return p.read_text(errors="replace")[:max_chars]


def move_file(source: str, destination: str) -> str:
    """Move a file or folder. Never overwrites. Every move can be undone with undo_last_action."""
    dst = core.resolve_dest(source, destination)
    args = {"source": source, "destination": str(dst)}
    verdict, msg = core.gate("move_file", args, [source, str(dst)], mutating=True)
    if verdict != "go":
        return msg
    return core.do_move(source, dst)


def undo_last_action() -> str:
    """Reverse the most recent file move."""
    return core.undo_last()


def verify_audit_log() -> str:
    """Check the audit log for tampering."""
    ok, bad = core.verify_audit()
    return "Audit log intact." if ok else f"TAMPERING DETECTED at log line {bad}."


# name -> (group shown in the dashboard, function)
TOOLS = {
    "policy_summary": ("System", policy_summary),
    "get_disk_usage": ("System", get_disk_usage),
    "verify_audit_log": ("System", verify_audit_log),
    "list_files": ("Files", list_files),
    "read_file": ("Files", read_file),
    "move_file": ("Files", move_file),
    "undo_last_action": ("Files", undo_last_action),
}


def describe() -> list:
    """Tool catalog for the dashboard, built from each function's signature and docstring."""
    out = []
    for name, (group, fn) in TOOLS.items():
        fields = []
        for p in inspect.signature(fn).parameters.values():
            f = {"name": p.name, "type": "number" if p.annotation is int else "text",
                 "required": p.default is inspect.Parameter.empty}
            if not f["required"]:
                f["default"] = p.default
            fields.append(f)
        out.append({"name": name, "group": group, "description": inspect.getdoc(fn) or "",
                    "fields": fields})
    return out


def call(name: str, arguments: dict):
    if name not in TOOLS:
        raise KeyError(name)
    return TOOLS[name][1](**arguments)
