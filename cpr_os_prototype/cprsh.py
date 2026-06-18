#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any, Iterable

STATE_DIR = Path(".cpr")
LOG_FILE = STATE_DIR / "events.jsonl"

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

@dataclass
class Outcome:
    kind: str
    value: Any = None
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

def ensure_state() -> None:
    STATE_DIR.mkdir(exist_ok=True)
    LOG_FILE.touch(exist_ok=True)

def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()

def append_event(op: str, payload: dict[str, Any], outcome: Outcome) -> None:
    ensure_state()
    event = {"time": time.time(), "op": op, "payload": payload, "outcome": asdict(outcome)}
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

def cmd_init(args: argparse.Namespace) -> Outcome:
    ensure_state()
    return Outcome.continue_({"state_dir": str(STATE_DIR), "log_file": str(LOG_FILE)})

def cmd_log(args: argparse.Namespace) -> Outcome:
    ensure_state()
    events = [json.loads(line) for line in LOG_FILE.read_text(encoding="utf-8").splitlines() if line.strip()]
    return Outcome.continue_(events[-args.tail:] if args.tail else events)

def cmd_pop(args: argparse.Namespace) -> Outcome:
    text = read_text(args.file)
    distinctions = extract_distinctions(text)
    return Outcome.continue_({
        "file": args.file,
        "hash": sha256_text(text),
        "distinction_count": len(distinctions),
        "distinctions": distinctions,
    })

def word_projection(text: str) -> dict[str, int]:
    words = re.findall(r"[a-zA-Z][a-zA-Z'-]*", text.lower())
    counts: dict[str, int] = {}
    for word in words:
        counts[word] = counts.get(word, 0) + 1
    return dict(sorted(counts.items(), key=lambda item: (-item[1], item[0])))

def cmd_collapse(args: argparse.Namespace) -> Outcome:
    text = read_text(args.file)
    top = dict(list(word_projection(text).items())[: args.top])
    return Outcome.collapse({
        "file": args.file,
        "projection": "word_frequency",
        "top_terms": top,
        "lost_structure": [
            "sentence order",
            "argument structure",
            "negation scope",
            "distinction boundaries",
            "provenance",
        ],
    })

def cmd_refuse(args: argparse.Namespace) -> Outcome:
    projected = read_text(args.projected_file)
    original = read_text(args.original_file)
    original_distinctions = set(extract_distinctions(original))
    projected_distinctions = set(extract_distinctions(projected))
    lost = sorted(original_distinctions - projected_distinctions)
    if lost:
        return Outcome.refuse(
            "projection loses reachability-relevant distinctions",
            {
                "original": args.original_file,
                "projected": args.projected_file,
                "lost_distinction_count": len(lost),
                "lost_distinctions": lost,
            },
        )
    return Outcome.continue_({"message": "no explicit distinction loss detected"})

def load_graph(path: str) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))

def reachable(graph: dict[str, Any], blocked_edges: Iterable[Iterable[str]] | None = None) -> set[str]:
    blocked = {tuple(edge) for edge in (blocked_edges or [])}
    edges: dict[str, list[str]] = {node: [] for node in graph["nodes"]}
    for source, target in graph["edges"]:
        edges.setdefault(source, []).append(target)

    start = graph.get("start", graph["nodes"][0])
    seen: set[str] = set()
    stack = [start]
    while stack:
        node = stack.pop()
        if node in seen:
            continue
        seen.add(node)
        for target in edges.get(node, []):
            if (node, target) not in blocked:
                stack.append(target)
    return seen

def cmd_graph(args: argparse.Namespace) -> Outcome:
    graph = load_graph(args.file)
    before = reachable(graph, graph.get("blocked_edges", []))
    after = reachable(graph, [])
    return Outcome.continue_({
        "file": args.file,
        "start": graph.get("start", graph["nodes"][0]),
        "reachable_before_repair": sorted(before),
        "reachable_after_repair": sorted(after),
        "reachability_gained_by_repair": sorted(after - before),
    })

def cmd_health(args: argparse.Namespace) -> Outcome:
    graph = load_graph(args.file)
    before = reachable(graph, graph.get("blocked_edges", []))
    after = reachable(graph, [])
    total = max(1, len(graph["nodes"]))
    return Outcome.continue_({
        "health_metric": "reachable_nodes / total_nodes",
        "before_repair": round(len(before) / total, 3),
        "after_repair": round(len(after) / total, 3),
        "delta": round((len(after) - len(before)) / total, 3),
    })

def cmd_repair(args: argparse.Namespace) -> Outcome:
    graph = load_graph(args.file)
    before = reachable(graph, graph.get("blocked_edges", []))
    repaired = dict(graph)
    repaired["blocked_edges"] = []
    after = reachable(repaired, [])
    Path(args.output).write_text(json.dumps(repaired, indent=2), encoding="utf-8")
    return Outcome.continue_({
        "input": args.file,
        "output": args.output,
        "removed_blocked_edges": graph.get("blocked_edges", []),
        "reachability_gained": sorted(after - before),
    })

def cmd_bind(args: argparse.Namespace) -> Outcome:
    left = read_text(args.left)
    right = read_text(args.right)
    combined = {
        "left": {"path": args.left, "hash": sha256_text(left)},
        "right": {"path": args.right, "hash": sha256_text(right)},
        "bound_distinctions": extract_distinctions(left + "\n" + right),
    }
    Path(args.output).write_text(json.dumps(combined, indent=2), encoding="utf-8")
    return Outcome.continue_({"output": args.output, "bound": combined})

def print_outcome(outcome: Outcome) -> None:
    if outcome.kind == "refuse":
        print(f"REFUSE: {outcome.reason}")
    else:
        print(outcome.kind.upper())
    if outcome.value is not None:
        print(json.dumps(outcome.value, indent=2, ensure_ascii=False))

def main() -> int:
    parser = argparse.ArgumentParser(description="CPR/Spherepop userspace shell")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init")

    p = sub.add_parser("log")
    p.add_argument("--tail", type=int, default=20)

    p = sub.add_parser("pop")
    p.add_argument("file")

    p = sub.add_parser("collapse")
    p.add_argument("file")
    p.add_argument("--top", type=int, default=20)

    p = sub.add_parser("refuse")
    p.add_argument("projected_file")
    p.add_argument("original_file")

    p = sub.add_parser("graph")
    p.add_argument("file")

    p = sub.add_parser("health")
    p.add_argument("file")

    p = sub.add_parser("repair")
    p.add_argument("file")
    p.add_argument("-o", "--output", default="repaired_graph.json")

    p = sub.add_parser("bind")
    p.add_argument("left")
    p.add_argument("right")
    p.add_argument("-o", "--output", default="binding.json")

    args = parser.parse_args()
    handlers = {
        "init": cmd_init,
        "log": cmd_log,
        "pop": cmd_pop,
        "collapse": cmd_collapse,
        "refuse": cmd_refuse,
        "graph": cmd_graph,
        "health": cmd_health,
        "repair": cmd_repair,
        "bind": cmd_bind,
    }
    outcome = handlers[args.cmd](args)
    append_event(args.cmd, vars(args), outcome)
    print_outcome(outcome)
    return 0 if outcome.kind != "refuse" else 2

if __name__ == "__main__":
    raise SystemExit(main())
