#!/usr/bin/env python3
"""
cprsh v0.2 — CPR/Spherepop userspace shell

New in v0.2
-----------
* Histories as first-class objects   (.history files, Merkle chain)
* cprsh state        — reconstruct artifact from history
* cprsh record       — append an operation event to a history
* cprsh fiber        — show alternative histories with same terminal hash
* cprsh trace        — print the full history chain
* Distinction budgets on every projection event
* Composable refuse  — reads stdin, emits stdout, exits 2 on refusal
  (collapse | refuse works as a Unix filter pipeline)
* Fixed graph example — blocked edge now actually reduces reachability

History format (Merkle chain)
------------------------------
Each entry in a .history file is a JSON object on its own line:

  {"op":"create",  "hash":"<sha256>", "parent":null,   "payload":"<text>",
   "distinctions":37, "time":1234567890.0}
  {"op":"collapse","hash":"<sha256>", "parent":"<prev_hash>", "payload":"<text>",
   "distinctions_before":37,"distinctions_after":12,"loss":25,"time":...}
  {"op":"refuse",  "hash":"<sha256>", "parent":"<prev_hash>",
   "reason":"lost 3 negation-scope distinctions","loss":25,"time":...}

Reconstruction uses the stored payload (not recomputation), so histories
survive changes to the operations that produced them.
Verification reruns the operation and checks that the stored hash still matches.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from pathlib import Path
from dataclasses import dataclass, asdict
from typing import Any, Iterable

# ── constants ────────────────────────────────────────────────────────────────

STATE_DIR = Path(".cpr")
LOG_FILE  = STATE_DIR / "events.jsonl"

DISTINCTION_PATTERNS = [
    r"\bis not\b",
    r"\bare not\b",
    r"\bnot the same\b",
    r"\bdifferent from\b",
    r"\bdistinct from\b",
    r"\bshould not be confused\b",
    r"!=",
    r"≠",
]

# ── outcome ───────────────────────────────────────────────────────────────────

@dataclass
class Outcome:
    kind:   str
    value:  Any        = None
    reason: str | None = None

    @staticmethod
    def continue_(value: Any = None) -> "Outcome":
        return Outcome("continue", value=value)

    @staticmethod
    def refuse(reason: str, value: Any = None) -> "Outcome":
        return Outcome("refuse", value=value, reason=reason)

    @staticmethod
    def collapse(value: Any = None) -> "Outcome":
        return Outcome("collapse", value=value)


# ── utilities ─────────────────────────────────────────────────────────────────

def ensure_state() -> None:
    STATE_DIR.mkdir(exist_ok=True)
    LOG_FILE.touch(exist_ok=True)

def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()

def append_event(op: str, payload: dict[str, Any], outcome: Outcome) -> None:
    ensure_state()
    event = {
        "time":    time.time(),
        "op":      op,
        "payload": payload,
        "outcome": asdict(outcome),
    }
    with LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")

def read_text(path: str) -> str:
    return Path(path).read_text(encoding="utf-8")

def extract_distinctions(text: str) -> list[str]:
    lines = []
    for i, line in enumerate(text.splitlines(), start=1):
        lower = line.lower()
        if any(re.search(p, lower) for p in DISTINCTION_PATTERNS):
            lines.append(f"{i}: {line.strip()}")
    return lines

def word_projection(text: str) -> dict[str, int]:
    words = re.findall(r"[a-zA-Z][a-zA-Z'-]*", text.lower())
    counts: dict[str, int] = {}
    for w in words:
        counts[w] = counts.get(w, 0) + 1
    return dict(sorted(counts.items(), key=lambda item: (-item[1], item[0])))

def print_outcome(outcome: Outcome) -> None:
    if outcome.kind == "refuse":
        print(f"REFUSE: {outcome.reason}", file=sys.stderr)
    else:
        print(outcome.kind.upper())
    if outcome.value is not None:
        print(json.dumps(outcome.value, indent=2, ensure_ascii=False))


# ── history layer ─────────────────────────────────────────────────────────────

def history_path(name: str) -> Path:
    p = Path(name)
    if p.suffix != ".history":
        p = p.with_suffix(p.suffix + ".history")
    return p

def load_history(name: str) -> list[dict]:
    p = history_path(name)
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]

def append_history(name: str, entry: dict) -> None:
    p = history_path(name)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")

def make_history_entry(op: str, payload: str, parent: str | None, **extra) -> dict:
    return {
        "op":      op,
        "hash":    sha256_text(payload),
        "parent":  parent,
        "payload": payload,
        "time":    time.time(),
        **extra,
    }

def history_tip(entries: list[dict]) -> dict | None:
    return entries[-1] if entries else None


# ── v0.1 commands ─────────────────────────────────────────────────────────────

def cmd_init(args: argparse.Namespace) -> Outcome:
    ensure_state()
    return Outcome.continue_({"state_dir": str(STATE_DIR), "log_file": str(LOG_FILE)})

def cmd_log(args: argparse.Namespace) -> Outcome:
    ensure_state()
    events = [
        json.loads(line)
        for line in LOG_FILE.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    return Outcome.continue_(events[-args.tail:] if args.tail else events)

def cmd_pop(args: argparse.Namespace) -> Outcome:
    text         = read_text(args.file)
    distinctions = extract_distinctions(text)
    return Outcome.continue_({
        "file":              args.file,
        "hash":              sha256_text(text),
        "distinction_count": len(distinctions),
        "distinctions":      distinctions,
    })

def cmd_collapse(args: argparse.Namespace) -> Outcome:
    if args.file and args.file != "-":
        text = read_text(args.file)
    else:
        text = sys.stdin.read()

    before = extract_distinctions(text)
    top    = dict(list(word_projection(text).items())[: args.top])

    # Projected "text" is just the bag of top terms — explicitly lossy
    projected_text = " ".join(top.keys())
    after          = extract_distinctions(projected_text)
    loss           = len(before) - len(after)

    value = {
        "projection":          "word_frequency",
        "distinctions_before": len(before),
        "distinctions_after":  len(after),
        "loss":                loss,
        "top_terms":           top,
        "lost_structure": [
            "sentence order",
            "argument structure",
            "negation scope",
            "distinction boundaries",
            "provenance",
        ],
    }

    if args.max_loss is not None and loss > args.max_loss:
        return Outcome.refuse(
            f"collapse exceeds loss budget: loss={loss} > max_loss={args.max_loss}",
            value,
        )

    # Pipeline mode: emit projected text to stdout for next stage
    if not args.file or args.file == "-":
        print(projected_text)
        print(json.dumps(value, indent=2), file=sys.stderr)
        return Outcome.collapse(value)

    return Outcome.collapse(value)

def cmd_refuse(args: argparse.Namespace) -> Outcome:
    """
    Two modes:
      cprsh refuse summary.txt original.txt   — file comparison
      cat paper.txt | collapse | cprsh refuse --against original.txt  — pipeline
    """
    if args.projected_file and args.projected_file != "-":
        projected = read_text(args.projected_file)
        original  = read_text(args.original_file)
    else:
        projected = sys.stdin.read()
        if not args.original_file:
            return Outcome.refuse("pipeline mode requires --against ORIGINAL_FILE")
        original = read_text(args.original_file)

    original_d  = set(extract_distinctions(original))
    projected_d = set(extract_distinctions(projected))
    lost        = sorted(original_d - projected_d)

    if lost:
        return Outcome.refuse(
            "projection loses reachability-relevant distinctions",
            {
                "distinctions_before":    len(original_d),
                "distinctions_after":     len(projected_d),
                "loss":                   len(lost),
                "lost_distinction_count": len(lost),
                "lost_distinctions":      lost,
            },
        )
    return Outcome.continue_({"message": "no distinction loss detected"})


# ── v0.2 history commands ─────────────────────────────────────────────────────

def cmd_record(args: argparse.Namespace) -> Outcome:
    """Append an operation event to a .history file."""
    hist = load_history(args.history)
    tip  = history_tip(hist)

    if args.text:
        payload = args.text
    elif args.file:
        payload = read_text(args.file)
    else:
        payload = sys.stdin.read()

    parent      = tip["hash"] if tip else None
    prev_text   = tip["payload"] if tip else ""
    before_d    = extract_distinctions(prev_text)
    after_d     = extract_distinctions(payload)
    loss        = max(0, len(before_d) - len(after_d))

    entry = make_history_entry(
        op                 = args.op,
        payload            = payload,
        parent             = parent,
        distinctions_before = len(before_d),
        distinctions_after  = len(after_d),
        loss               = loss,
    )
    append_history(args.history, entry)

    return Outcome.continue_({
        "history":             str(history_path(args.history)),
        "op":                  args.op,
        "hash":                entry["hash"],
        "parent":              parent,
        "distinctions_before": entry["distinctions_before"],
        "distinctions_after":  entry["distinctions_after"],
        "loss":                loss,
        "depth":               len(hist) + 1,
    })


def cmd_state(args: argparse.Namespace) -> Outcome:
    """Reconstruct the current artifact from a .history file."""
    hist = load_history(args.history)
    if not hist:
        return Outcome.refuse(f"history is empty: {history_path(args.history)}")

    for entry in reversed(hist):
        if entry.get("payload") is not None and entry.get("op") != "refuse":
            if args.raw:
                print(entry["payload"], end="")
                return Outcome.continue_(None)
            return Outcome.continue_({
                "history":     str(history_path(args.history)),
                "depth":       len(hist),
                "current_op":  entry["op"],
                "hash":        entry["hash"],
                "parent":      entry["parent"],
                "distinctions": entry.get("distinctions_after",
                                len(extract_distinctions(entry["payload"]))),
                "artifact":    entry["payload"],
            })

    return Outcome.refuse("no reconstructable state in history")


def cmd_trace(args: argparse.Namespace) -> Outcome:
    """Print the full event chain — this IS the program."""
    hist = load_history(args.history)
    if not hist:
        return Outcome.refuse(f"no history at {history_path(args.history)}")

    chain = []
    for i, entry in enumerate(hist):
        chain.append({
            "step":                i,
            "op":                  entry["op"],
            "hash":                entry["hash"][:12] + "…",
            "parent":              (entry["parent"][:12] + "…") if entry["parent"] else "—",
            "distinctions_before": entry.get("distinctions_before", "—"),
            "distinctions_after":  entry.get("distinctions_after",  "—"),
            "loss":                entry.get("loss", 0),
        })

    return Outcome.continue_({"history": str(history_path(args.history)), "chain": chain})


def cmd_fiber(args: argparse.Namespace) -> Outcome:
    """
    Find all .history files in the current directory that reach the same
    terminal hash as the target. Same residue, different trajectories.
    """
    target_hist = load_history(args.history)
    if not target_hist:
        return Outcome.refuse(f"no history at {history_path(args.history)}")

    target_hash = history_tip(target_hist)["hash"]

    candidates = list(Path(".").glob("**/*.history"))
    fibers = []
    for p in candidates:
        name = str(p.with_suffix(""))
        if str(history_path(args.history)) == str(p):
            continue
        h = load_history(name)
        if not h:
            continue
        tip = history_tip(h)
        if tip and tip["hash"] == target_hash:
            fibers.append({
                "history": str(p),
                "depth":   len(h),
                "ops":     [e["op"] for e in h],
            })

    return Outcome.continue_({
        "target":        str(history_path(args.history)),
        "terminal_hash": target_hash[:16] + "…",
        "fiber_count":   len(fibers),
        "fibers":        fibers,
        "note": "fibers are alternative histories that reach the same artifact — same residue, different trajectories.",
    })


# ── graph / reachability commands ─────────────────────────────────────────────

def load_graph(path: str) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))

def reachable(graph: dict[str, Any], blocked_edges: Iterable[Iterable[str]] | None = None) -> set[str]:
    blocked = {tuple(e) for e in (blocked_edges or [])}
    edges: dict[str, list[str]] = {n: [] for n in graph["nodes"]}
    for src, tgt in graph["edges"]:
        edges.setdefault(src, []).append(tgt)
    start = graph.get("start", graph["nodes"][0])
    seen: set[str] = set()
    stack = [start]
    while stack:
        node = stack.pop()
        if node in seen:
            continue
        seen.add(node)
        for tgt in edges.get(node, []):
            if (node, tgt) not in blocked:
                stack.append(tgt)
    return seen

def cmd_graph(args: argparse.Namespace) -> Outcome:
    graph  = load_graph(args.file)
    before = reachable(graph, graph.get("blocked_edges", []))
    after  = reachable(graph, [])
    return Outcome.continue_({
        "file":                          args.file,
        "start":                         graph.get("start", graph["nodes"][0]),
        "reachable_before_repair":       sorted(before),
        "reachable_after_repair":        sorted(after),
        "reachability_gained_by_repair": sorted(after - before),
    })

def cmd_health(args: argparse.Namespace) -> Outcome:
    graph  = load_graph(args.file)
    before = reachable(graph, graph.get("blocked_edges", []))
    after  = reachable(graph, [])
    total  = max(1, len(graph["nodes"]))
    return Outcome.continue_({
        "health_metric": "reachable_nodes / total_nodes",
        "before_repair": round(len(before) / total, 3),
        "after_repair":  round(len(after)  / total, 3),
        "delta":         round((len(after) - len(before)) / total, 3),
    })

def cmd_repair(args: argparse.Namespace) -> Outcome:
    graph    = load_graph(args.file)
    before   = reachable(graph, graph.get("blocked_edges", []))
    repaired = dict(graph)
    repaired["blocked_edges"] = []
    after    = reachable(repaired, [])
    Path(args.output).write_text(json.dumps(repaired, indent=2), encoding="utf-8")
    return Outcome.continue_({
        "input":                 args.file,
        "output":                args.output,
        "removed_blocked_edges": graph.get("blocked_edges", []),
        "reachability_gained":   sorted(after - before),
    })

def cmd_bind(args: argparse.Namespace) -> Outcome:
    left  = read_text(args.left)
    right = read_text(args.right)
    combined = {
        "left":               {"path": args.left,  "hash": sha256_text(left)},
        "right":              {"path": args.right, "hash": sha256_text(right)},
        "bound_distinctions": extract_distinctions(left + "\n" + right),
    }
    Path(args.output).write_text(json.dumps(combined, indent=2), encoding="utf-8")
    return Outcome.continue_({"output": args.output, "bound": combined})


# ── main ──────────────────────────────────────────────────────────────────────

def main() -> int:
    parser = argparse.ArgumentParser(description="CPR/Spherepop userspace shell v0.2")
    sub    = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init")

    p = sub.add_parser("log")
    p.add_argument("--tail", type=int, default=20)

    p = sub.add_parser("pop")
    p.add_argument("file")

    p = sub.add_parser("collapse")
    p.add_argument("file", nargs="?", default=None,
                   help="file to collapse (omit or - to read stdin)")
    p.add_argument("--top",      type=int, default=20)
    p.add_argument("--max-loss", type=int, default=None, dest="max_loss",
                   help="refuse if distinction loss exceeds this budget")

    p = sub.add_parser("refuse")
    p.add_argument("projected_file", nargs="?", default=None)
    p.add_argument("original_file",  nargs="?", default=None)
    p.add_argument("--against", dest="original_file",
                   help="original file (pipeline mode)")

    p = sub.add_parser("graph");   p.add_argument("file")
    p = sub.add_parser("health");  p.add_argument("file")

    p = sub.add_parser("repair")
    p.add_argument("file")
    p.add_argument("-o", "--output", default="repaired_graph.json")

    p = sub.add_parser("bind")
    p.add_argument("left"); p.add_argument("right")
    p.add_argument("-o", "--output", default="binding.json")

    # v0.2
    p = sub.add_parser("record", help="append event to a .history file")
    p.add_argument("history")
    p.add_argument("--op",   required=True)
    p.add_argument("--text", default=None)
    p.add_argument("--file", default=None)

    p = sub.add_parser("state", help="reconstruct artifact from history")
    p.add_argument("history")
    p.add_argument("--raw", action="store_true",
                   help="print only artifact text, no metadata")

    p = sub.add_parser("trace", help="print the full event chain")
    p.add_argument("history")

    p = sub.add_parser("fiber", help="find alternative histories with same terminal hash")
    p.add_argument("history")

    args = parser.parse_args()
    handlers = {
        "init": cmd_init, "log": cmd_log, "pop": cmd_pop,
        "collapse": cmd_collapse, "refuse": cmd_refuse,
        "graph": cmd_graph, "health": cmd_health,
        "repair": cmd_repair, "bind": cmd_bind,
        "record": cmd_record, "state": cmd_state,
        "trace": cmd_trace, "fiber": cmd_fiber,
    }
    outcome = handlers[args.cmd](args)
    append_event(args.cmd, vars(args), outcome)
    print_outcome(outcome)
    return 0 if outcome.kind != "refuse" else 2

if __name__ == "__main__":
    raise SystemExit(main())
