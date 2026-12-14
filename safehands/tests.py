"""Run: python tests.py  (uses a throwaway fake home; touches none of your real files)"""
import json
import os
import sys
import tempfile
from pathlib import Path

tmp = Path(tempfile.mkdtemp())
os.environ["HOME"] = str(tmp)
os.environ["USERPROFILE"] = str(tmp)
os.environ["SAFEHANDS_HOME"] = str(tmp / ".safehands")
for d in ("Downloads", "Documents", "Secret"):
    (tmp / d).mkdir()
(tmp / "Downloads" / "a.txt").write_text("hello")
(tmp / "Documents" / "tax.txt").write_text("private")
(tmp / "Secret" / "pw.txt").write_text("hunter2")

import core  # noqa: E402

passed = 0


def check(name, cond):
    global passed
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        sys.exit(1)
    passed += 1


# 1. folder tiers
check("downloads is auto", core.classify(str(tmp / "Downloads/a.txt"))[0] == "auto")
check("documents needs ask", core.classify(str(tmp / "Documents/tax.txt"))[0] == "ask")
check("unlisted folder denied", core.classify(str(tmp / "Secret/pw.txt"))[0] == "deny")
check("../ traversal denied", core.classify(str(tmp / "Downloads/../Secret/pw.txt"))[0] == "deny")
try:
    (tmp / "Downloads" / "link").symlink_to(tmp / "Secret", target_is_directory=True)
    check("symlink escape denied", core.classify(str(tmp / "Downloads/link/pw.txt"))[0] == "deny")
except OSError:
    print("SKIP symlink test (Windows needs Developer Mode or admin to create symlinks)")
    passed += 1

# 2. approval flow
args = {"path": str(tmp / "Documents/tax.txt")}
v, msg = core.gate("read_file", args, [args["path"]])
check("document read blocked pending approval", v == "stop" and "APPROVAL REQUIRED" in msg)
aid = core.list_pending()[0][0]
v, _ = core.gate("read_file", args, [args["path"]])
check("still blocked without approval (agent can't self-approve)", v == "stop")
core.set_approval(aid, "approved")
v, _ = core.gate("read_file", args, [args["path"]])
check("allowed after user approves", v == "go")
v, _ = core.gate("read_file", args, [args["path"]])
check("approval is single-use (replay blocked)", v == "stop")
other = {"path": str(tmp / "Documents/other.txt")}
v, _ = core.gate("read_file", other, [other["path"]])
check("approval doesn't transfer to a different file", v == "stop")

# 3. dry run, real move, undo
src, dst = str(tmp / "Downloads/a.txt"), tmp / "Downloads/sorted/a.txt"
v, msg = core.gate("move_file", {"s": src}, [src, str(dst)], mutating=True)
check("dry-run by default", v == "dry" and Path(src).exists())
pol = core.load_policy()
pol["dry_run"] = False
core.POLICY_FILE.write_text(json.dumps(pol))
v, _ = core.gate("move_file", {"s": src}, [src, str(dst)], mutating=True)
check("live move allowed", v == "go")
core.do_move(src, dst)
check("file moved", dst.exists() and not Path(src).exists())
core.undo_last()
check("undo restores file", Path(src).exists() and not dst.exists())
(tmp / "Downloads/b.txt").write_text("b")
check("never overwrites", "Refused" in core.do_move(str(tmp / "Downloads/b.txt"), Path(src)))

(tmp / "Downloads/blockfile").write_text("x")  # a FILE where a folder is needed -> the move must fail cleanly
res = core.do_move(str(tmp / "Downloads/b.txt"), tmp / "Downloads/blockfile/b.txt")
check("a move that cannot happen fails cleanly, file untouched", res.startswith("Failed") and (tmp / "Downloads/b.txt").exists())

# 4. audit log
ok, _ = core.verify_audit()
check("audit chain valid", ok)
lines = core.AUDIT_FILE.read_text().splitlines()
lines[1] = lines[1].replace("approval_requested", "executed")
core.AUDIT_FILE.write_text("\n".join(lines) + "\n")
ok, bad = core.verify_audit()
check(f"tampering detected (line {bad})", not ok)

# 4b. folder listings must never be silently cut short
import tools  # noqa: E402
out = tools.list_files(str(tmp / "Downloads"), limit=1)
check("long folder listing says it was truncated", "more entries not shown" in out)

# 5. rate limit
pol["max_actions_per_hour"] = 1
core.POLICY_FILE.write_text(json.dumps(pol))
core._rate_ok()
v, _ = core.gate("list_files", {}, [str(tmp / "Downloads")])
check("rate limit enforced", v == "stop")

# 6. broken policy file fails closed with a helpful message
core.POLICY_FILE.write_text('{"auto_roots": ["D:\\Downloads"]}')
try:
    core.load_policy()
    check("bad policy file is rejected", False)
except RuntimeError as e:
    check("bad policy file is rejected with a hint", "forward slashes" in str(e))

# 7. dry-run moves must not use up the hourly limit
pol["dry_run"], pol["max_actions_per_hour"] = True, 1
core.POLICY_FILE.write_text(json.dumps(pol))
res = [core.gate("move_file", {"n": i}, [src, str(dst)], mutating=True)[0] for i in range(3)]
check("dry-run moves do not consume the rate limit", res == ["dry", "dry", "dry"])

print(f"\nAll {passed} checks passed.")
