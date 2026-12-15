"""SafeHands CLI: the human side. The AI agent has no access to these commands."""
import argparse
import datetime
import json

import core


def main():
    ap = argparse.ArgumentParser(prog="safehands")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("pending", help="list actions waiting for approval")
    for name in ("approve", "deny"):
        s = sub.add_parser(name)
        s.add_argument("id", type=int)
    u = sub.add_parser("undo", help="undo file moves, newest first")
    u.add_argument("--count", type=int, default=1, help="how many moves to undo")
    u.add_argument("--all", action="store_true", help="undo every move that can still be undone")
    sub.add_parser("verify", help="check audit log integrity")
    sub.add_parser("policy", help="show current policy")
    sub.add_parser("live", help="turn OFF dry-run (agent will really move files)")
    sub.add_parser("dry", help="turn ON dry-run")
    a = ap.parse_args()

    if a.cmd == "pending":
        rows = core.list_pending()
        for i, summary, ts in rows:
            print(f"[{i}] {datetime.datetime.fromtimestamp(ts):%H:%M:%S}  {summary}")
        if not rows:
            print("Nothing pending.")
    elif a.cmd in ("approve", "deny"):
        status = "approved" if a.cmd == "approve" else "denied"
        print("Done." if core.set_approval(a.id, status) else "No such pending approval.")
    elif a.cmd == "undo":
        done = 0
        for _ in range(10 ** 9 if a.all else a.count):
            msg = core.undo_last()
            if not msg.startswith("Undone"):
                print(msg)
                break
            done += 1
        print(f"Undone {done} move(s).")
    elif a.cmd == "verify":
        ok, bad = core.verify_audit()
        print("Audit log intact." if ok else f"TAMPERING DETECTED at line {bad}")
    elif a.cmd == "policy":
        print(json.dumps(core.load_policy(), indent=2))
    elif a.cmd in ("live", "dry"):
        pol = core.load_policy()
        pol["dry_run"] = a.cmd == "dry"
        core.POLICY_FILE.write_text(json.dumps(pol, indent=2))
        print(f"dry_run = {pol['dry_run']}")


if __name__ == "__main__":
    main()
