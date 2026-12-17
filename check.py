#!/usr/bin/env python3
"""Standalone Agent Capsule v0.1 conformance checker. Needs only `jsonschema`.

usage: python check.py <capsule-dir> [--allow-missing-git]

Independent of any runtime, so other implementations can test against the spec.
"""

import hashlib
import json
import sys
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

HERE = Path(__file__).parent / "schemas"
V = {k: Draft202012Validator(json.loads((HERE / f"{k}.schema.json").read_text()),
                             format_checker=FormatChecker())
     for k in ("manifest", "task", "event", "message", "checkpoint")}


def canon(o):
    return json.dumps(o, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def jsonl(p):
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


def check(root: Path, allow_missing_git=False) -> list[str]:
    errs = []

    def schema(kind, obj, where):
        errs.extend(f"{where}: {e.message}" for e in V[kind].iter_errors(obj))

    for rel, kind in (("manifest.json", "manifest"), ("task.json", "task")):
        p = root / rel
        if not p.exists():
            errs.append(f"missing {rel}")
            continue
        schema(kind, json.loads(p.read_text(encoding="utf-8")), rel)
    t = root / "state" / "transcript.jsonl"
    if not t.exists():
        errs.append("missing state/transcript.jsonl")
    else:
        for i, m in enumerate(jsonl(t)):
            schema("message", m, f"transcript:{i + 1}")
    for cp in sorted((root / "checkpoints").glob("*.json")) if (root / "checkpoints").exists() else []:
        schema("checkpoint", json.loads(cp.read_text()), f"checkpoints/{cp.name}")
    ev = root / "events.jsonl"
    if not ev.exists():
        errs.append("missing events.jsonl")
    else:
        prev = "0" * 64
        for i, e in enumerate(jsonl(ev)):
            schema("event", e, f"event:{i}")
            if e.get("seq") != i:
                errs.append(f"event:{i}: seq is {e.get('seq')}")
                break
            if e.get("prev_hash") != prev:
                errs.append(f"event:{i}: prev_hash does not link")
                break
            body = {k: e.get(k) for k in ("seq", "ts", "type", "data", "prev_hash")}
            h = hashlib.sha256(canon(body).encode()).hexdigest()
            if h != e.get("hash"):
                errs.append(f"event:{i}: hash mismatch")
                break
            prev = h
    if not (root / "workspace").is_dir():
        errs.append("missing workspace/")
    elif not (root / "workspace.git").is_dir() and not allow_missing_git:
        if (root / "workspace" / ".git").is_dir():
            errs.append("old layout: the repository must be workspace.git/, next to workspace/ (§8)")
        else:
            errs.append("missing workspace.git/ (the workspace repository)")
    return errs


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    problems = check(Path(sys.argv[1]), "--allow-missing-git" in sys.argv)
    for p in problems:
        print("FAIL", p)
    print("conforms to Agent Capsule v0.1" if not problems else f"{len(problems)} problem(s)")
    sys.exit(1 if problems else 0)
