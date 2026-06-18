#!/usr/bin/env python3
"""
cprsh v0.3 — history-native runtime

Architecture
------------
  history (event DAG)
      ↓  record / branch / merge
  projection (collapse / pop)
      ↓  distinction ledger
  state (reconstruction)
      ↓  reach
  reachability (future set)
      ↓  admissibility policy
  constraint (refuse / continue)

New in v0.3
-----------
  Event DAGs        — parents is a list; histories can branch and merge
  branch            — fork a new named branch from any commit hash
  merge             — create a merge commit from two branch heads
  reach             — compute available / blocked futures from current history state
  Distinction ledger — events store {preserved, lost, gained} sets, not scalars
  sdiff             — semantic diff between two files or history states
  verify            — replay and validate a history chain (hash + parent + budget)
  Admissibility policies — report.policy constrains operations on report.history
  suggest-repair    — enumerate repair candidates with reachability gain estimate
  Refusal objects   — refusals enter the history chain as first-class events

History format (event DAG, Merkle structure)
--------------------------------------------
Each line in a .history file is a JSON event:

  {
    "op":      "create",
    "hash":    "<sha256 of payload>",
    "parents": [],                    ← list; [] = root, [h] = linear, [a,b] = merge
    "payload": "...",
    "ledger":  {
      "preserved": ["memory != storage"],
      "lost":      [],
      "gained":    ["memory != storage"]
    },
    "time": 1234567890.0
  }

Backward-compatible with v0.2 (single "parent" string is auto-upgraded on load).

Verification replays the operation and checks:
  1. sha256(payload) == stored hash
  2. parent hashes exist in the chain
  3. ledger delta is consistent with stored payload vs parent payload
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from pathlib import Path
from dataclasses import dataclass, field, asdict
from typing import Any, Iterable

# ── constants ─────────────────────────────────────────────────────────────────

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
    r"\bcannot be\b",
    r"\bmust not\b",
    r"\bshould not\b",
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

def print_outcome(outcome: Outcome) -> None:
    if outcome.kind == "refuse":
        print(f"REFUSE: {outcome.reason}", file=sys.stderr)
    else:
        print(outcome.kind.upper())
    if outcome.value is not None:
        print(json.dumps(outcome.value, indent=2, ensure_ascii=False))


# ── distinction engine ────────────────────────────────────────────────────────

def extract_distinctions(text: str) -> set[str]:
    """
    Extract distinction-bearing sentences from text.
    Returns a set of canonical strings (lowercased, stripped).
    Each sentence is tested individually so multi-sentence texts don't conflate.
    Pluggable: replace this function to use a parser, semantic model, or LLM.
    The ledger format (preserved/lost/gained sets) is stable regardless.
    """
    found = set()
    # Split on sentence boundaries (. ! ?) as well as newlines
    raw_sentences = re.split(r"(?<=[.!?])\s+|\n+", text)
    for sentence in raw_sentences:
        stripped = sentence.strip().rstrip(".!?").strip()
        if not stripped:
            continue
        lower = stripped.lower() + "."
        if any(re.search(p, lower) for p in DISTINCTION_PATTERNS):
            found.add(lower)
    return found

def compute_ledger(parent_text: str, current_text: str) -> dict:
    """Compute distinction delta between parent and current payload."""
    before = extract_distinctions(parent_text)
    after  = extract_distinctions(current_text)
    return {
        "preserved": sorted(before & after),
        "lost":      sorted(before - after),
        "gained":    sorted(after  - before),
        "loss":      len(before - after),
        "gain":      len(after  - before),
        "count_before": len(before),
        "count_after":  len(after),
    }

def word_projection(text: str) -> dict[str, int]:
    words = re.findall(r"[a-zA-Z][a-zA-Z'-]*", text.lower())
    counts: dict[str, int] = {}
    for w in words:
        counts[w] = counts.get(w, 0) + 1
    return dict(sorted(counts.items(), key=lambda i: (-i[1], i[0])))


# ── history layer (event DAG) ─────────────────────────────────────────────────

def history_path(name: str) -> Path:
    p = Path(name)
    if p.suffix != ".history":
        p = p.with_suffix(p.suffix + ".history")
    return p

def _upgrade_entry(e: dict) -> dict:
    """v0.2 compat: single 'parent' string → 'parents' list."""
    if "parent" in e and "parents" not in e:
        e["parents"] = [e.pop("parent")] if e["parent"] else []
    elif "parents" not in e:
        e["parents"] = []
    return e

def load_history(name: str) -> list[dict]:
    p = history_path(name)
    if not p.exists():
        return []
    return [_upgrade_entry(json.loads(line))
            for line in p.read_text(encoding="utf-8").splitlines()
            if line.strip()]

def append_history(name: str, entry: dict) -> None:
    p = history_path(name)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")

def make_entry(
    op:       str,
    payload:  str,
    parents:  list[str],
    ledger:   dict,
    **extra,
) -> dict:
    return {
        "op":      op,
        "hash":    sha256_text(payload),
        "parents": parents,
        "payload": payload,
        "ledger":  ledger,
        "time":    time.time(),
        **extra,
    }

def history_tip(entries: list[dict]) -> dict | None:
    return entries[-1] if entries else None

def history_index(entries: list[dict]) -> dict[str, dict]:
    """hash → entry lookup."""
    return {e["hash"]: e for e in entries}

def history_children(entries: list[dict]) -> dict[str, list[str]]:
    """hash → list of child hashes."""
    children: dict[str, list[str]] = {}
    for e in entries:
        for p in e.get("parents", []):
            children.setdefault(p, []).append(e["hash"])
    return children

def history_heads(entries: list[dict]) -> list[dict]:
    """Entries with no children — branch tips."""
    children = history_children(entries)
    return [e for e in entries if e["hash"] not in children]

def ancestors(hash_: str, idx: dict[str, dict]) -> set[str]:
    """All ancestor hashes of a given entry."""
    seen: set[str] = set()
    stack = [hash_]
    while stack:
        h = stack.pop()
        if h in seen or h not in idx:
            continue
        seen.add(h)
        stack.extend(idx[h].get("parents", []))
    return seen


# ── policy layer ──────────────────────────────────────────────────────────────

def policy_path(history_name: str) -> Path:
    p = history_path(history_name)
    return p.with_suffix(".policy")

def load_policy(history_name: str) -> dict | None:
    pp = policy_path(history_name)
    if not pp.exists():
        return None
    return json.loads(pp.read_text(encoding="utf-8"))

def check_policy(policy: dict, op: str, ledger: dict) -> Outcome | None:
    """
    Returns a Refuse outcome if the operation violates policy, else None.
    Policy fields:
      allowed_ops     — list of permitted op names (omit = all allowed)
      denied_ops      — list of forbidden op names
      max_loss        — integer; refuse if ledger loss exceeds this
      must_preserve   — list of distinction strings that must never be lost
    """
    if policy is None:
        return None
    denied = policy.get("denied_ops", [])
    if op in denied:
        return Outcome.refuse(f"policy: operation '{op}' is denied")
    allowed = policy.get("allowed_ops")
    if allowed and op not in allowed:
        return Outcome.refuse(f"policy: operation '{op}' not in allowed_ops")
    max_loss = policy.get("max_loss")
    if max_loss is not None and ledger["loss"] > max_loss:
        return Outcome.refuse(
            f"policy: distinction loss {ledger['loss']} exceeds max_loss={max_loss}",
            {"lost": ledger["lost"]},
        )
    must_preserve = policy.get("must_preserve", [])
    # A distinction is "preserved" if its concept appears anywhere in the
    # post-operation state — either carried over (preserved) or restated (gained).
    # We check the full after-set: preserved ∪ gained.
    after_distinctions = set(ledger.get("preserved", [])) | set(ledger.get("gained", []))
    violations = []
    for required in must_preserve:
        req_lower = required.lower()
        concept_present = any(req_lower in d for d in after_distinctions)
        if not concept_present:
            violations.append(required)
    if violations:
        return Outcome.refuse(
            "policy: must_preserve distinctions were lost",
            {"violations": violations, "lost": ledger["lost"]},
        )
    return None


# ── reachability (history-native) ─────────────────────────────────────────────

def compute_reach(entries: list[dict]) -> dict:
    """
    Compute future reachability from the current history state.

    'Available futures' = ops reachable from the current head without passing
    through a Refuse event.

    'Blocked futures' = branch tips that are Refuse events — trajectories that
    were attempted but rejected. The distinction is preserved in the history.

    'Continuations' = the set of non-refuse head ops (what could happen next).
    """
    heads = history_heads(entries)
    available = []
    blocked   = []
    for head in heads:
        if head["op"] == "refuse":
            blocked.append({
                "op":     head["op"],
                "reason": head.get("reason", ""),
                "hash":   head["hash"][:12] + "…",
                "lost":   head.get("ledger", {}).get("lost", []),
            })
        else:
            available.append({
                "op":   head["op"],
                "hash": head["hash"][:12] + "…",
                "distinctions": head.get("ledger", {}).get("count_after", 0),
            })

    # Continuations: what ops *could* follow any available head?
    # (In a full system this would check a process graph. Here we report the
    #  logical continuation ops that aren't currently present as children.)
    all_ops = {e["op"] for e in entries}
    continuation_hints = sorted({
        "edit", "summarize", "publish", "archive", "revise", "translate"
    } - all_ops)

    return {
        "available_futures":  available,
        "blocked_futures":    blocked,
        "continuation_hints": continuation_hints,
        "reachability_score": len(available) / max(1, len(heads)),
        "note": (
            "blocked_futures are Refuse events in the history — "
            "trajectories attempted but rejected. "
            "reachability_score = available / total heads."
        ),
    }


# ── graph reachability (v0.1 / v0.2 compat) ──────────────────────────────────

def load_graph(path: str) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))

def graph_reachable(
    graph: dict[str, Any],
    blocked_edges: Iterable[Iterable[str]] | None = None,
) -> set[str]:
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


# ── commands ──────────────────────────────────────────────────────────────────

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
    distinctions = sorted(extract_distinctions(text))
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

    before_d = extract_distinctions(text)
    top       = dict(list(word_projection(text).items())[: args.top])
    projected = " ".join(top.keys())
    after_d   = extract_distinctions(projected)

    ledger = {
        "preserved": sorted(before_d & after_d),
        "lost":      sorted(before_d - after_d),
        "gained":    [],
        "loss":      len(before_d - after_d),
        "count_before": len(before_d),
        "count_after":  len(after_d),
    }

    value = {
        "projection":   "word_frequency",
        "top_terms":    top,
        "ledger":       ledger,
        "lost_structure": [
            "sentence order", "argument structure",
            "negation scope", "distinction boundaries", "provenance",
        ],
    }

    if args.max_loss is not None and ledger["loss"] > args.max_loss:
        return Outcome.refuse(
            f"collapse exceeds loss budget: loss={ledger['loss']} > max_loss={args.max_loss}",
            value,
        )

    if not args.file or args.file == "-":
        sys.stdout.write(projected + "\n")
        sys.stdout.flush()
        print(json.dumps(value, indent=2), file=sys.stderr)
        return Outcome.collapse(value)

    return Outcome.collapse(value)

def cmd_refuse(args: argparse.Namespace) -> Outcome:
    if args.projected_file and args.projected_file != "-":
        projected = read_text(args.projected_file)
        original  = read_text(args.original_file)
    else:
        projected = sys.stdin.read()
        if not args.original_file:
            return Outcome.refuse("pipeline mode requires --against ORIGINAL_FILE")
        original = read_text(args.original_file)

    ledger = compute_ledger(original, projected)
    if ledger["lost"]:
        return Outcome.refuse(
            "projection loses reachability-relevant distinctions",
            {"ledger": ledger},
        )
    return Outcome.continue_({"message": "no distinction loss detected", "ledger": ledger})

def cmd_sdiff(args: argparse.Namespace) -> Outcome:
    """Semantic diff: gained / lost / preserved distinctions between two texts."""
    a = read_text(args.file_a)
    b = read_text(args.file_b)
    ledger = compute_ledger(a, b)
    return Outcome.continue_({
        "from": args.file_a,
        "to":   args.file_b,
        "ledger": ledger,
    })

# ── history commands ──────────────────────────────────────────────────────────

def cmd_record(args: argparse.Namespace) -> Outcome:
    hist   = load_history(args.history)
    tip    = history_tip(hist)
    policy = load_policy(args.history)

    if args.text:
        payload = args.text
    elif args.file:
        payload = read_text(args.file)
    else:
        payload = sys.stdin.read()

    parent_payload = tip["payload"] if tip else ""
    parents        = [tip["hash"]] if tip else []
    ledger         = compute_ledger(parent_payload, payload)

    # Policy check — violation is recorded as a Refuse event, not silently blocked
    violation = check_policy(policy, args.op, ledger)
    if violation:
        refuse_entry = make_entry(
            op      = "refuse",
            payload = payload,
            parents = parents,
            ledger  = ledger,
            reason  = violation.reason,
        )
        append_history(args.history, refuse_entry)
        return violation

    entry = make_entry(op=args.op, payload=payload, parents=parents, ledger=ledger)
    append_history(args.history, entry)

    return Outcome.continue_({
        "history": str(history_path(args.history)),
        "op":      args.op,
        "hash":    entry["hash"],
        "parents": parents,
        "ledger":  ledger,
        "depth":   len(hist) + 1,
    })

def cmd_branch(args: argparse.Namespace) -> Outcome:
    """
    Fork a new .history file from an existing one at a given commit hash.
    If --from-hash is omitted, branches from the current tip.
    """
    src_hist = load_history(args.source)
    if not src_hist:
        return Outcome.refuse(f"source history is empty: {history_path(args.source)}")

    idx = history_index(src_hist)

    if args.from_hash:
        # Find entry by prefix match
        matches = [h for h in idx if h.startswith(args.from_hash)]
        if not matches:
            return Outcome.refuse(f"hash prefix not found: {args.from_hash}")
        if len(matches) > 1:
            return Outcome.refuse(f"ambiguous hash prefix: {args.from_hash}")
        fork_hash = matches[0]
    else:
        fork_hash = history_tip(src_hist)["hash"]

    # Collect ancestors of fork point (inclusive) in topological order
    fork_ancestors = ancestors(fork_hash, idx) | {fork_hash}
    branch_entries = [e for e in src_hist if e["hash"] in fork_ancestors]

    dest = history_path(args.dest)
    if dest.exists() and not args.force:
        return Outcome.refuse(f"destination exists: {dest} (use --force to overwrite)")

    with dest.open("w", encoding="utf-8") as f:
        for e in branch_entries:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")

    return Outcome.continue_({
        "source":     str(history_path(args.source)),
        "dest":       str(dest),
        "fork_point": fork_hash[:16] + "…",
        "depth":      len(branch_entries),
        "note": "new branch inherits history up to fork point; subsequent records diverge.",
    })

def cmd_merge(args: argparse.Namespace) -> Outcome:
    """
    Create a merge commit in TARGET that has both TARGET tip and SOURCE tip as parents.
    --payload TEXT or --file FILE provides the merged artifact content.
    """
    target_hist = load_history(args.target)
    source_hist = load_history(args.source)
    if not target_hist:
        return Outcome.refuse(f"target history is empty")
    if not source_hist:
        return Outcome.refuse(f"source history is empty")

    target_tip = history_tip(target_hist)
    source_tip = history_tip(source_hist)

    if args.payload:
        payload = args.payload
    elif args.file:
        payload = read_text(args.file)
    else:
        return Outcome.refuse("merge requires --payload TEXT or --file FILE")

    parents = [target_tip["hash"], source_tip["hash"]]

    # Ledger relative to target parent (primary)
    ledger = compute_ledger(target_tip["payload"], payload)

    entry = make_entry(
        op       = "merge",
        payload  = payload,
        parents  = parents,
        ledger   = ledger,
        sources  = [str(history_path(args.source))],
    )
    append_history(args.target, entry)

    return Outcome.continue_({
        "target":        str(history_path(args.target)),
        "merged_from":   str(history_path(args.source)),
        "hash":          entry["hash"],
        "parents":       parents,
        "ledger":        ledger,
    })

def cmd_state(args: argparse.Namespace) -> Outcome:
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
                "parents":     entry.get("parents", []),
                "ledger":      entry.get("ledger", {}),
                "artifact":    entry["payload"],
            })

    return Outcome.refuse("no reconstructable state in history")

def cmd_trace(args: argparse.Namespace) -> Outcome:
    """Print the event DAG — this IS the program."""
    hist = load_history(args.history)
    if not hist:
        return Outcome.refuse(f"no history at {history_path(args.history)}")

    chain = []
    for i, e in enumerate(hist):
        chain.append({
            "step":    i,
            "op":      e["op"],
            "hash":    e["hash"][:12] + "…",
            "parents": [p[:12] + "…" for p in e.get("parents", [])],
            "ledger_summary": {
                "preserved": len(e.get("ledger", {}).get("preserved", [])),
                "lost":      len(e.get("ledger", {}).get("lost", [])),
                "gained":    len(e.get("ledger", {}).get("gained", [])),
            },
            "op_type": (
                "root"  if not e.get("parents") else
                "merge" if len(e.get("parents", [])) > 1 else
                "refuse" if e["op"] == "refuse" else
                "linear"
            ),
        })

    return Outcome.continue_({"history": str(history_path(args.history)), "chain": chain})

def cmd_why(args: argparse.Namespace) -> Outcome:
    """
    Explain the current artifact by walking backward through the DAG and
    summarizing the decisive events. Makes the runtime explanatory, not just
    historical.
    """
    hist = load_history(args.history)
    if not hist:
        return Outcome.refuse(f"no history at {history_path(args.history)}")

    explanation = []
    cumulative_distinctions = 0

    for e in hist:
        op      = e["op"]
        ledger  = e.get("ledger", {})
        loss    = ledger.get("loss", 0)
        gain    = ledger.get("gain", 0)
        parents = e.get("parents", [])
        n_parents = len(parents)

        if op == "refuse":
            reason = e.get("reason", "unknown reason")
            lost   = ledger.get("lost", [])
            line = f"✗ {op}: REFUSED — {reason}"
            if lost:
                line += f"\n     lost: {'; '.join(lost)}"
            explanation.append({"event": op, "type": "refuse", "summary": line,
                                 "loss": loss, "gain": gain})
            # Refusals don't advance cumulative state
            continue

        if n_parents == 0:
            cumulative_distinctions = ledger.get("count_after", 0)
            gained = ledger.get("gained", [])
            line = f"  {op}: introduced {gain} distinction(s)"
            if gained:
                line += f"\n     gained: {'; '.join(gained)}"

        elif n_parents > 1:
            preserved = ledger.get("preserved", [])
            cumulative_distinctions = ledger.get("count_after", cumulative_distinctions)
            line = f"  {op} (merge, {n_parents} parents): preserved {len(preserved)} distinction(s)"
            if preserved:
                line += f"\n     preserved: {'; '.join(preserved)}"

        else:
            cumulative_distinctions = ledger.get("count_after", cumulative_distinctions)
            preserved = ledger.get("preserved", [])
            lost_     = ledger.get("lost", [])
            gained_   = ledger.get("gained", [])
            parts = []
            if gain  > 0: parts.append(f"gained {gain}")
            if len(preserved) > 0: parts.append(f"preserved {len(preserved)}")
            if loss  > 0: parts.append(f"lost {loss}")
            line = f"  {op}: {', '.join(parts) if parts else 'no change'}"
            if loss > 0 and lost_:
                line += f"\n     lost: {'; '.join(lost_)}"
            if gain > 0 and gained_:
                line += f"\n     gained: {'; '.join(gained_)}"

        explanation.append({
            "event": op,
            "type": "merge" if n_parents > 1 else ("root" if n_parents == 0 else "linear"),
            "summary": line,
            "loss": loss,
            "gain": gain,
            "cumulative_distinctions": cumulative_distinctions,
        })

    # Find the current artifact
    current = None
    for e in reversed(hist):
        if e.get("payload") and e.get("op") != "refuse":
            current = e
            break

    total_loss = sum(s["loss"] for s in explanation)
    total_gain = sum(s["gain"] for s in explanation)
    refused    = [s for s in explanation if s["type"] == "refuse"]

    narrative_lines = [
        f"Current artifact in '{history_path(args.history)}' exists because:",
    ]
    for s in explanation:
        narrative_lines.append(s["summary"])

    if refused:
        narrative_lines.append(
            f"\n{len(refused)} operation(s) were refused and preserved as blocked branches."
        )

    narrative_lines.append(
        f"\nNet: +{total_gain} gained, -{total_loss} lost, "
        f"{cumulative_distinctions} distinction(s) in current state."
    )

    return Outcome.continue_({
        "history":  str(history_path(args.history)),
        "depth":    len(hist),
        "explanation": explanation,
        "narrative": "\n".join(narrative_lines),
        "current_hash": current["hash"] if current else None,
        "current_distinctions": cumulative_distinctions,
        "total_loss": total_loss,
        "total_gain": total_gain,
        "refused_count": len(refused),
    })


def cmd_fiber(args: argparse.Namespace) -> Outcome:
    target_hist = load_history(args.history)
    if not target_hist:
        return Outcome.refuse(f"no history at {history_path(args.history)}")

    target_hash = history_tip(target_hist)["hash"]
    candidates  = list(Path(".").glob("**/*.history"))
    fibers      = []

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
        "note": "same residue, different trajectories — π⁻¹(artifact).",
    })

def cmd_reach(args: argparse.Namespace) -> Outcome:
    """Reachability as a first-class runtime object over a history."""
    hist = load_history(args.history)
    if not hist:
        return Outcome.refuse(f"no history at {history_path(args.history)}")

    result = compute_reach(hist)
    result["history"] = str(history_path(args.history))
    result["depth"]   = len(hist)
    return Outcome.continue_(result)

def cmd_verify(args: argparse.Namespace) -> Outcome:
    """
    Replay and validate a history chain.
    For each entry checks:
      1. sha256(payload) == stored hash
      2. parent hashes exist in this file (cross-file refs warned, not errored)
      3. Ledger set identity: D_{t+1} = (D_t − L_t) ∪ G_t
         i.e. the stored distinction sets are internally consistent
      4. Ledger recomputation: recomputed loss/gained match stored values
    """
    hist = load_history(args.history)
    if not hist:
        return Outcome.refuse(f"no history at {history_path(args.history)}")

    seen:       set[str]  = set()
    results:    list[dict] = []
    errors:     list[str]  = []
    # Running distinction set — recomputed independently of stored ledger
    running_D:  set[str]  = set()

    for i, e in enumerate(hist):
        step_errors = []
        short = e["hash"][:12] + "…"

        # 1. Hash integrity
        computed = sha256_text(e.get("payload", ""))
        if computed != e["hash"]:
            step_errors.append(
                f"hash mismatch: stored={short} computed={computed[:12]}…"
            )

        # 2. Parent existence (cross-history refs are warnings only)
        for p in e.get("parents", []):
            if p not in seen:
                step_errors.append(
                    f"warn: parent {p[:12]}… not in this file "
                    f"(cross-history ref — expected for merges)"
                )

        stored_ledger = e.get("ledger")
        payload       = e.get("payload", "")
        op            = e["op"]

        if stored_ledger and op != "refuse":
            # 3. Ledger set identity: D_{t+1} = (D_t − L_t) ∪ G_t
            stored_preserved = set(stored_ledger.get("preserved", []))
            stored_lost      = set(stored_ledger.get("lost",      []))
            stored_gained    = set(stored_ledger.get("gained",    []))

            # Check: preserved = D_t ∩ D_{t+1} — must be subset of running_D
            spurious_preserved = stored_preserved - running_D
            if spurious_preserved:
                step_errors.append(
                    f"ledger.preserved contains strings not in prior D: "
                    f"{sorted(spurious_preserved)}"
                )

            # Check: lost = D_t − D_{t+1} — must be subset of running_D
            spurious_lost = stored_lost - running_D
            if spurious_lost:
                step_errors.append(
                    f"ledger.lost contains strings not in prior D: "
                    f"{sorted(spurious_lost)}"
                )

            # Check: the set equation holds
            reconstructed_D = (running_D - stored_lost) | stored_gained
            current_D       = extract_distinctions(payload)
            if reconstructed_D != current_D:
                step_errors.append(
                    f"ledger set identity violated: "
                    f"(D_t − lost) ∪ gained ≠ extract(payload). "
                    f"diff={(reconstructed_D ^ current_D)}"
                )

            # 4. Recomputed loss/gain match stored scalars
            idx            = {x["hash"]: x for x in hist[:i]}
            parent_hashes  = e.get("parents", [])
            parent_payload = ""
            if parent_hashes and parent_hashes[0] in idx:
                parent_payload = idx[parent_hashes[0]].get("payload", "")
            recomputed = compute_ledger(parent_payload, payload)

            if recomputed["loss"] != stored_ledger.get("loss"):
                step_errors.append(
                    f"ledger.loss mismatch: stored={stored_ledger.get('loss')} "
                    f"recomputed={recomputed['loss']}"
                )
            if set(recomputed["lost"]) != stored_lost:
                step_errors.append(
                    f"ledger.lost mismatch: "
                    f"stored={sorted(stored_lost)} "
                    f"recomputed={recomputed['lost']}"
                )
            if set(recomputed["gained"]) != stored_gained:
                step_errors.append(
                    f"ledger.gained mismatch: "
                    f"stored={sorted(stored_gained)} "
                    f"recomputed={recomputed['gained']}"
                )

            # Advance running distinction set
            running_D = current_D
        elif op == "refuse":
            # Refuse events don't advance the running distinction state
            pass
        else:
            # No stored ledger — just advance from payload
            running_D = extract_distinctions(payload)

        seen.add(e["hash"])

        is_warn_only = all("warn:" in err for err in step_errors)
        status = "✓" if not step_errors else ("⚠" if is_warn_only else "✗")
        is_error = bool(step_errors) and not is_warn_only

        results.append({
            "step":   i,
            "op":     op,
            "hash":   short,
            "status": status,
            "errors": step_errors,
        })
        if is_error:
            errors.extend(err for err in step_errors if "warn:" not in err)

    valid = len(errors) == 0
    value = {
        "history":             str(history_path(args.history)),
        "depth":               len(hist),
        "valid":               valid,
        "steps":               results,
        "errors":              errors,
        "final_distinctions":  sorted(running_D),
    }
    if valid:
        return Outcome.continue_(value)
    return Outcome.refuse("history has verification errors", value)


def cmd_snapshot(args: argparse.Namespace) -> Outcome:
    """
    Emit a point-in-time summary of a history's state:
      state_hash, distinctions, reachable_futures, blocked_futures.

    This is the runtime equivalent of a theorem state — a named,
    verifiable checkpoint that can be compared across time.
    """
    hist = load_history(args.history)
    if not hist:
        return Outcome.refuse(f"no history at {history_path(args.history)}")

    # Current artifact
    current = None
    for e in reversed(hist):
        if e.get("payload") and e.get("op") != "refuse":
            current = e
            break
    if current is None:
        return Outcome.refuse("no reconstructable state in history")

    # Reachability
    reach_data = compute_reach(hist)

    # Distinction set from the current entry's ledger (or recompute)
    if current.get("ledger", {}).get("count_after") is not None:
        distinctions = (
            current["ledger"].get("preserved", []) +
            current["ledger"].get("gained", [])
        )
        # Deduplicate while preserving intent
        seen_d: set[str] = set()
        deduped = []
        for d in distinctions:
            if d not in seen_d:
                seen_d.add(d)
                deduped.append(d)
        distinctions = sorted(deduped)
    else:
        distinctions = sorted(extract_distinctions(current["payload"]))

    snap = {
        "history":          str(history_path(args.history)),
        "depth":            len(hist),
        "state_hash":       current["hash"],
        "current_op":       current["op"],
        "distinctions":     distinctions,
        "distinction_count": len(distinctions),
        "reachable_futures":  reach_data["available_futures"],
        "blocked_futures":    reach_data["blocked_futures"],
        "reachability_score": reach_data["reachability_score"],
        "refused_count":    sum(1 for e in hist if e["op"] == "refuse"),
        "time":             time.time(),
    }

    if args.output:
        Path(args.output).write_text(
            json.dumps(snap, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        snap["written_to"] = args.output

    return Outcome.continue_(snap)

# ── graph commands (v0.1 / v0.2 compat) ──────────────────────────────────────

def cmd_graph(args: argparse.Namespace) -> Outcome:
    graph  = load_graph(args.file)
    before = graph_reachable(graph, graph.get("blocked_edges", []))
    after  = graph_reachable(graph, [])
    return Outcome.continue_({
        "file":  args.file,
        "start": graph.get("start", graph["nodes"][0]),
        "reachable_before_repair":       sorted(before),
        "reachable_after_repair":        sorted(after),
        "reachability_gained_by_repair": sorted(after - before),
    })

def cmd_health(args: argparse.Namespace) -> Outcome:
    graph  = load_graph(args.file)
    before = graph_reachable(graph, graph.get("blocked_edges", []))
    after  = graph_reachable(graph, [])
    total  = max(1, len(graph["nodes"]))
    return Outcome.continue_({
        "health_metric": "reachable_nodes / total_nodes",
        "before_repair": round(len(before) / total, 3),
        "after_repair":  round(len(after)  / total, 3),
        "delta":         round((len(after) - len(before)) / total, 3),
    })

def cmd_repair(args: argparse.Namespace) -> Outcome:
    graph    = load_graph(args.file)
    before   = graph_reachable(graph, graph.get("blocked_edges", []))
    repaired = dict(graph)
    repaired["blocked_edges"] = []
    after    = graph_reachable(repaired, [])
    Path(args.output).write_text(json.dumps(repaired, indent=2), encoding="utf-8")
    return Outcome.continue_({
        "input":                 args.file,
        "output":                args.output,
        "removed_blocked_edges": graph.get("blocked_edges", []),
        "reachability_gained":   sorted(after - before),
    })

def cmd_suggest_repair(args: argparse.Namespace) -> Outcome:
    """
    Enumerate repair candidates for a graph, ordered by reachability gain.
    Instead of automatically repairing, produces a ranked list of options.
    """
    graph  = load_graph(args.file)
    before = graph_reachable(graph, graph.get("blocked_edges", []))
    blocked = graph.get("blocked_edges", [])

    candidates = []
    # Option 1: unblock each blocked edge individually
    for edge in blocked:
        trial_blocked = [e for e in blocked if e != edge]
        gained = graph_reachable(graph, trial_blocked) - before
        candidates.append({
            "action":  "unblock_edge",
            "edge":    edge,
            "reachability_gain": len(gained),
            "nodes_gained":      sorted(gained),
        })

    # Option 2: add a direct edge from any reachable node to any unreachable node
    unreachable = set(graph["nodes"]) - before
    for src in sorted(before):
        for tgt in sorted(unreachable):
            trial_graph = dict(graph)
            trial_graph["edges"] = graph["edges"] + [[src, tgt]]
            gained = graph_reachable(trial_graph, blocked) - before
            if gained:
                candidates.append({
                    "action":  "add_edge",
                    "edge":    [src, tgt],
                    "reachability_gain": len(gained),
                    "nodes_gained":      sorted(gained),
                })

    candidates.sort(key=lambda c: -c["reachability_gain"])

    return Outcome.continue_({
        "file":                  args.file,
        "reachable_now":         sorted(before),
        "unreachable_now":       sorted(set(graph["nodes"]) - before),
        "repair_candidates":     candidates[:args.top],
        "note": "candidates ordered by reachability gain; repair is your decision.",
    })

def cmd_bind(args: argparse.Namespace) -> Outcome:
    left  = read_text(args.left)
    right = read_text(args.right)
    ledger = compute_ledger(left, left + "\n" + right)
    combined = {
        "left":   {"path": args.left,  "hash": sha256_text(left)},
        "right":  {"path": args.right, "hash": sha256_text(right)},
        "ledger": ledger,
    }
    Path(args.output).write_text(json.dumps(combined, indent=2), encoding="utf-8")
    return Outcome.continue_({"output": args.output, "bound": combined})


# ── main ──────────────────────────────────────────────────────────────────────

def main() -> int:
    parser = argparse.ArgumentParser(description="cprsh v0.3 — history-native runtime")
    sub    = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init")

    p = sub.add_parser("log"); p.add_argument("--tail", type=int, default=20)

    p = sub.add_parser("pop"); p.add_argument("file")

    p = sub.add_parser("collapse")
    p.add_argument("file", nargs="?", default=None)
    p.add_argument("--top",      type=int, default=20)
    p.add_argument("--max-loss", type=int, default=None, dest="max_loss")

    p = sub.add_parser("refuse")
    p.add_argument("projected_file", nargs="?", default=None)
    p.add_argument("original_file",  nargs="?", default=None)
    p.add_argument("--against", dest="original_file")

    p = sub.add_parser("sdiff", help="semantic diff between two files")
    p.add_argument("file_a"); p.add_argument("file_b")

    p = sub.add_parser("graph");  p.add_argument("file")
    p = sub.add_parser("health"); p.add_argument("file")

    p = sub.add_parser("repair")
    p.add_argument("file"); p.add_argument("-o","--output",default="repaired_graph.json")

    p = sub.add_parser("suggest-repair", help="enumerate repair candidates")
    p.add_argument("file")
    p.add_argument("--top", type=int, default=5, dest="top")

    p = sub.add_parser("bind")
    p.add_argument("left"); p.add_argument("right")
    p.add_argument("-o","--output",default="binding.json")

    # history
    p = sub.add_parser("record")
    p.add_argument("history")
    p.add_argument("--op",   required=True)
    p.add_argument("--text", default=None)
    p.add_argument("--file", default=None)

    p = sub.add_parser("branch", help="fork a new history from a commit")
    p.add_argument("source")
    p.add_argument("dest")
    p.add_argument("--from-hash", default=None, dest="from_hash")
    p.add_argument("--force", action="store_true")

    p = sub.add_parser("merge", help="merge two histories")
    p.add_argument("target")
    p.add_argument("source")
    p.add_argument("--payload", default=None)
    p.add_argument("--file",    default=None)

    p = sub.add_parser("state")
    p.add_argument("history")
    p.add_argument("--raw", action="store_true")

    p = sub.add_parser("trace")
    p.add_argument("history")

    p = sub.add_parser("fiber")
    p.add_argument("history")

    p = sub.add_parser("why", help="explain the current artifact via decisive events")
    p.add_argument("history")

    p = sub.add_parser("reach", help="reachability as a first-class runtime object")
    p.add_argument("history")

    p = sub.add_parser("verify", help="replay and validate a history chain")
    p.add_argument("history")

    p = sub.add_parser("snapshot", help="point-in-time state summary (theorem checkpoint)")
    p.add_argument("history")
    p.add_argument("-o", "--output", default=None,
                   help="write snapshot JSON to this file")

    args = parser.parse_args()
    handlers = {
        "init": cmd_init, "log": cmd_log, "pop": cmd_pop,
        "collapse": cmd_collapse, "refuse": cmd_refuse, "sdiff": cmd_sdiff,
        "graph": cmd_graph, "health": cmd_health,
        "repair": cmd_repair, "suggest-repair": cmd_suggest_repair,
        "bind": cmd_bind,
        "record": cmd_record, "branch": cmd_branch, "merge": cmd_merge,
        "state": cmd_state, "trace": cmd_trace, "why": cmd_why, "fiber": cmd_fiber,
        "reach": cmd_reach, "verify": cmd_verify, "snapshot": cmd_snapshot,
    }
    outcome = handlers[args.cmd](args)
    append_event(args.cmd, vars(args), outcome)
    # In collapse pipeline mode, projected text has already been written to stdout.
    # print_outcome would pollute the pipe; the report went to stderr instead.
    pipeline_collapse = (args.cmd == "collapse" and (not getattr(args, "file", None) or args.file == "-"))
    if not pipeline_collapse:
        print_outcome(outcome)
    return 0 if outcome.kind != "refuse" else 2

if __name__ == "__main__":
    raise SystemExit(main())
