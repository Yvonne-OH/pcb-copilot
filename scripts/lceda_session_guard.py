#!/usr/bin/env python3
"""Reusable lceda-pro backup, SHA-256 manifest, and safe session guard.

Usage:
  python3 lceda_session_guard.py backup --src /path/to/projects --dst /path/to/backups --tag v439
  python3 lceda_session_guard.py verify-manifest --manifest /path/to/backups/v439_.../SHA256SUMS
  python3 lceda_session_guard.py close-all --dry-run
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import pathlib
import shutil
import subprocess
import sys


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def cmd_backup(args: argparse.Namespace) -> int:
    src = pathlib.Path(args.src).expanduser().resolve()
    dst_root = pathlib.Path(args.dst).expanduser().resolve()
    if dst_root.is_relative_to(src) or pathlib.Path(args.tag).name!=args.tag or not src.is_dir():
        return 2
    if not src.exists():
        print(f"ERROR: source not found: {src}", file=sys.stderr)
        return 2
    ts = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    tag = f"{args.tag}_{ts}" if args.tag else f"backup_{ts}"
    target = dst_root / tag
    if target.exists():
        print(f"ERROR: backup destination already exists: {target}", file=sys.stderr)
        return 2
    ignore = shutil.ignore_patterns("backups", "__pycache__", ".git", "*.pyc", ".DS_Store")
    def exclude(folder,names):
        return ignore(folder,names) | {n for n in names if n.startswith(".") or (pathlib.Path(folder)/n).is_symlink()}
    shutil.copytree(src, target / src.name, ignore=exclude)

    lines: list[str] = []
    for p in sorted((target / src.name).rglob("*")):
        if p.is_file():
            rel = p.relative_to(target)
            digest=sha256_file(p)
            if digest!=sha256_file(src/p.relative_to(target/src.name)):
                raise RuntimeError("Source changed during backup")
            lines.append(f"{digest}  {rel.as_posix()}")

    manifest = target / "SHA256SUMS"
    manifest.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"ok": True, "backup_dir": str(target), "files": len(lines), "manifest": str(manifest)}, ensure_ascii=False))
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    manifest = pathlib.Path(args.manifest).expanduser().resolve()
    base = manifest.parent
    checked = 0
    mismatched: list[str] = []
    missing: list[str] = []
    for raw in manifest.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        expected, rel = line.split("  ", 1)
        fp = base / rel
        if not fp.resolve().is_relative_to(base) or not fp.is_file():
            missing.append(rel)
            continue
        checked += 1
        if sha256_file(fp) != expected:
            mismatched.append(rel)
    ok = checked > 0 and not missing and not mismatched
    print(json.dumps({"ok": ok, "checked": checked, "missing": missing, "mismatched": mismatched}, ensure_ascii=False))
    return 0 if ok else 1


def _run_lceda(*cmd: str) -> dict:
    proc = subprocess.run(["lceda-pro", *cmd], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or proc.stdout.strip() or f"exit {proc.returncode}")
    return json.loads(proc.stdout)


def cmd_close_cli_sessions(args: argparse.Namespace) -> int:
    data = _run_lceda("session", "list")
    sessions = data.get("sessions") or data.get("value") or []
    cli_sessions = [s for s in sessions if s.get("origin") == "cli"]
    actions = []
    for s in cli_sessions:
        sid = s.get("sessionId") or s.get("id")
        if not sid or (not args.dry_run and args.session != sid):
            continue
        if args.dry_run:
            actions.append({"session": sid, "action": "would_close"})
        else:
            _run_lceda("session", "close", "--session", str(sid), "--destroy")
            actions.append({"session": sid, "action": "closed"})
    print(json.dumps({"ok": True, "cli_sessions_found": len(cli_sessions), "actions": actions}, ensure_ascii=False))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="lceda-pro backup and session safety helper")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_bk = sub.add_parser("backup", help="Create timestamped backup with SHA256SUMS")
    p_bk.add_argument("--src", required=True)
    p_bk.add_argument("--dst", required=True)
    p_bk.add_argument("--tag", default="snapshot")
    p_bk.set_defaults(func=cmd_backup)

    p_vf = sub.add_parser("verify-manifest", help="Verify SHA256SUMS file")
    p_vf.add_argument("--manifest", required=True)
    p_vf.set_defaults(func=cmd_verify)

    p_cl = sub.add_parser("close-cli-sessions", help="Close only CLI-opened lceda-pro sessions")
    p_cl.add_argument("--session",help="Exact CLI session ID, required unless dry run")
    p_cl.add_argument("--dry-run", action="store_true")
    p_cl.set_defaults(func=cmd_close_cli_sessions)

    args = parser.parse_args()
    if args.cmd=="close-cli-sessions" and not (args.dry_run or args.session):
        parser.error("supply --session or --dry-run")
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
