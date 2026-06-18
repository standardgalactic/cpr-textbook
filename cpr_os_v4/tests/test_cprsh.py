"""
tests/test_cprsh.py — cprsh v0.4 test suite

Organisation
------------
Each test class maps to a conceptual layer of the runtime:

  TestDistinctionEngine     — extraction and ledger arithmetic
  TestHistoryLayer          — record, state, trace (linear and DAG)
  TestReachability          — reach, CPR reachability theorems
  TestVerify                — hash integrity, set identity D_{t+1}=(D_t-L)∪G
  TestAdmissibilityPolicy   — policy enforcement and refused-branch storage
  TestBranchAndMerge        — DAG branching and merging
  TestFiber                 — fibers: π⁻¹(artifact)
  TestWhy                   — causal explanation
  TestSnapshot              — point-in-time theorem checkpoints
  TestGraphReachability     — graph-based reachability (CPR theorems)
  TestPipelineComposability — collapse | refuse as Unix filter
"""

import json
import os
import sys
import tempfile
from pathlib import Path

import pytest

# Add parent directory so we can import cprsh directly
sys.path.insert(0, str(Path(__file__).parent.parent))

import cprsh  # noqa: E402 — must come after sys.path insert


# ── helpers ───────────────────────────────────────────────────────────────────

def make_ns(**kwargs):
    """Build a minimal argparse.Namespace for calling cmd_* directly."""
    import argparse
    ns = argparse.Namespace(**kwargs)
    return ns


class TempDir:
    """Context manager: cd into a temp directory, clean up after."""
    def __enter__(self):
        self._orig = os.getcwd()
        self._tmp  = tempfile.mkdtemp()
        os.chdir(self._tmp)
        return Path(self._tmp)

    def __exit__(self, *_):
        os.chdir(self._orig)
        import shutil
        shutil.rmtree(self._tmp, ignore_errors=True)


def record(hist_name: str, op: str, text: str, policy_dict: dict | None = None) -> cprsh.Outcome:
    """Helper: write optional policy and call cmd_record."""
    if policy_dict is not None:
        pp = cprsh.policy_path(hist_name)
        pp.write_text(json.dumps(policy_dict), encoding="utf-8")
    else:
        pp = cprsh.policy_path(hist_name)
        if pp.exists():
            pp.unlink()
    ns = make_ns(history=hist_name, op=op, text=text, file=None)
    return cprsh.cmd_record(ns)


def build_linear_history(name: str, steps: list[tuple[str, str]]) -> None:
    """Build a named history from a list of (op, text) pairs."""
    for op, text in steps:
        record(name, op, text)


# ── distinction engine ────────────────────────────────────────────────────────

class TestDistinctionEngine:

    def test_is_not_pattern(self):
        d = cprsh.extract_distinctions("Memory is not storage.")
        assert "memory is not storage." in d

    def test_neq_symbol(self):
        d = cprsh.extract_distinctions("memory ≠ storage")
        assert len(d) == 1

    def test_multiple_sentences(self):
        text = (
            "Memory is not storage. "
            "A representation is not the thing represented. "
            "A label is not a trajectory."
        )
        d = cprsh.extract_distinctions(text)
        assert len(d) == 3

    def test_non_distinction_text(self):
        d = cprsh.extract_distinctions("The sky is blue. Reachability matters.")
        assert len(d) == 0

    def test_ledger_arithmetic(self):
        before = "Memory is not storage. A label is not a trajectory."
        after  = "Memory is not storage. Constraint shapes possibility."
        ledger = cprsh.compute_ledger(before, after)
        assert "memory is not storage." in ledger["preserved"]
        assert "a label is not a trajectory." in ledger["lost"]
        assert ledger["loss"] == 1
        assert ledger["gain"] == 0  # "Constraint shapes..." has no distinction pattern

    def test_ledger_set_identity(self):
        """D_{t+1} = (D_t − L_t) ∪ G_t holds for compute_ledger."""
        before = "Memory is not storage. A label is not a trajectory."
        after  = "Memory is not storage. A representation is not the thing represented."
        ledger = cprsh.compute_ledger(before, after)
        D_t   = cprsh.extract_distinctions(before)
        D_t1  = cprsh.extract_distinctions(after)
        reconstructed = (D_t - set(ledger["lost"])) | set(ledger["gained"])
        assert reconstructed == D_t1

    def test_empty_to_nonempty(self):
        ledger = cprsh.compute_ledger("", "Memory is not storage.")
        assert ledger["loss"] == 0
        assert ledger["gain"] == 1
        assert "memory is not storage." in ledger["gained"]

    def test_nonempty_to_empty(self):
        ledger = cprsh.compute_ledger("Memory is not storage.", "No distinctions here.")
        assert ledger["loss"] == 1
        assert ledger["gain"] == 0


# ── history layer ─────────────────────────────────────────────────────────────

class TestHistoryLayer:

    def test_record_creates_root(self):
        with TempDir():
            out = record("r", "create", "Memory is not storage.")
            assert out.kind == "continue"
            assert out.value["parents"] == []
            assert out.value["depth"] == 1

    def test_record_chains_parent(self):
        with TempDir():
            record("r", "create", "Memory is not storage.")
            out = record("r", "edit", "Memory is not storage. A label is not a trajectory.")
            assert len(out.value["parents"]) == 1
            assert out.value["depth"] == 2

    def test_state_returns_last_non_refuse(self):
        with TempDir():
            record("r", "create", "Memory is not storage.")
            record("r", "edit",   "Memory is not storage: reconstruction.")
            ns  = make_ns(history="r", raw=False)
            out = cprsh.cmd_state(ns)
            assert out.kind == "continue"
            assert "reconstruction" in out.value["artifact"]

    def test_state_skips_refuse_events(self):
        with TempDir():
            record("r", "create", "Memory is not storage.")
            # Inject a refuse event manually
            refuse_entry = cprsh.make_entry(
                op="refuse", payload="bad text", parents=[],
                ledger=cprsh.compute_ledger("", ""), reason="test"
            )
            cprsh.append_history("r", refuse_entry)
            ns  = make_ns(history="r", raw=False)
            out = cprsh.cmd_state(ns)
            assert out.kind == "continue"
            assert out.value["artifact"] == "Memory is not storage."

    def test_trace_shows_all_events(self):
        with TempDir():
            build_linear_history("r", [
                ("create",    "Memory is not storage."),
                ("summarize", "Memory reconstructs."),
                ("edit",      "Memory is not storage: it reconstructs."),
            ])
            ns  = make_ns(history="r")
            out = cprsh.cmd_trace(ns)
            ops = [s["op"] for s in out.value["chain"]]
            assert ops == ["create", "summarize", "edit"]

    def test_trace_op_types(self):
        with TempDir():
            build_linear_history("r", [
                ("create", "Memory is not storage."),
                ("edit",   "Memory is not storage: reconstruction."),
            ])
            ns    = make_ns(history="r")
            chain = cprsh.cmd_trace(ns).value["chain"]
            assert chain[0]["op_type"] == "root"
            assert chain[1]["op_type"] == "linear"

    def test_empty_history_state_refuses(self):
        with TempDir():
            ns  = make_ns(history="nonexistent", raw=False)
            out = cprsh.cmd_state(ns)
            assert out.kind == "refuse"


# ── reachability (CPR theorems as tests) ─────────────────────────────────────

class TestReachability:
    """
    These tests are executable versions of CPR reachability theorems.
    Each assertion corresponds to a claim in the manuscript.
    """

    def test_reachability_increases_after_repair(self):
        """
        Theorem: V_R(R(x)) ≥ V_R(x)
        Repair never decreases reachability.
        """
        graph = {
            "nodes": ["a", "b", "c", "d"],
            "edges": [["a","b"],["b","c"],["c","d"]],
            "blocked_edges": [["b","c"]],
            "start": "a",
        }
        before = cprsh.graph_reachable(graph, graph["blocked_edges"])
        after  = cprsh.graph_reachable(graph, [])
        assert len(after) >= len(before), "repair must not decrease reachability"
        assert "d" not in before, "d should be unreachable before repair"
        assert "d" in after,     "d should be reachable after repair"

    def test_blocked_edge_creates_unreachable_node(self):
        """
        A node reachable only through a blocked edge is unreachable.
        """
        graph = {
            "nodes": ["start", "middle", "only_via_blocked"],
            "edges": [["start","middle"],["middle","only_via_blocked"]],
            "blocked_edges": [["middle","only_via_blocked"]],
            "start": "start",
        }
        reachable = cprsh.graph_reachable(graph, graph["blocked_edges"])
        assert "only_via_blocked" not in reachable

    def test_repair_expands_reachability_monotonically(self):
        """
        Unblocking edges one at a time only ever grows the reachable set.
        """
        graph = {
            "nodes": ["a","b","c","d"],
            "edges": [["a","b"],["b","c"],["c","d"]],
            "blocked_edges": [["a","b"],["b","c"]],
            "start": "a",
        }
        sets = []
        blocked = list(graph["blocked_edges"])
        while blocked:
            sets.append(cprsh.graph_reachable(graph, blocked))
            blocked = blocked[:-1]
        sets.append(cprsh.graph_reachable(graph, []))

        for i in range(len(sets) - 1):
            assert sets[i] <= sets[i+1], (
                f"step {i}: reachability decreased after partial repair"
            )

    def test_refused_branch_is_blocked_future(self):
        """
        A Refuse event in the history appears as a blocked_future in reach.
        """
        with TempDir():
            record("r", "create", "Memory is not storage.")
            # Inject a refuse event
            hist = cprsh.load_history("r")
            tip  = cprsh.history_tip(hist)
            refuse_entry = cprsh.make_entry(
                op="refuse", payload="bad", parents=[tip["hash"]],
                ledger=cprsh.compute_ledger(tip["payload"], "bad"),
                reason="test refusal"
            )
            cprsh.append_history("r", refuse_entry)

            ns  = make_ns(history="r")
            out = cprsh.cmd_reach(ns)
            assert len(out.value["blocked_futures"]) == 1
            bf = out.value["blocked_futures"][0]
            assert bf["reason"] == "test refusal"

    def test_no_refused_futures_when_history_clean(self):
        """
        A history with no refuse events has no blocked futures.
        """
        with TempDir():
            build_linear_history("r", [
                ("create", "Memory is not storage."),
                ("edit",   "Memory is not storage: reconstruction."),
            ])
            ns  = make_ns(history="r")
            out = cprsh.cmd_reach(ns)
            assert out.value["blocked_futures"] == []

    def test_merge_combines_reachable_futures(self):
        """
        After a merge, the merged history contains events from both branches.
        verify should pass on the merged history (modulo cross-file parent warns).
        """
        with TempDir():
            build_linear_history("main", [
                ("create",    "Memory is not storage."),
                ("summarize", "Memory reconstructs."),
            ])
            # Branch and diverge
            ns = make_ns(source="main", dest="branch", from_hash=None, force=False)
            cprsh.cmd_branch(ns)
            record("branch", "translate",
                   "Memory is not storage: reconstruction differs from retention.")
            # Merge
            ns = make_ns(
                target="main", source="branch",
                payload="Memory is not storage: reconstruction from compressed history.",
                file=None,
            )
            cprsh.cmd_merge(ns)

            hist  = cprsh.load_history("main")
            merge = hist[-1]
            assert merge["op"] == "merge"
            assert len(merge["parents"]) == 2

    def test_health_score_between_zero_and_one(self):
        """Reachability health is always in [0, 1]."""
        graph = {
            "nodes": ["a","b","c"],
            "edges": [["a","b"],["b","c"]],
            "blocked_edges": [["a","b"]],
            "start": "a",
        }
        ns  = make_ns(file=None)
        # Call the logic directly
        before = cprsh.graph_reachable(graph, graph["blocked_edges"])
        after  = cprsh.graph_reachable(graph, [])
        total  = len(graph["nodes"])
        score_before = len(before) / total
        score_after  = len(after)  / total
        assert 0 <= score_before <= 1
        assert 0 <= score_after  <= 1
        assert score_after >= score_before


# ── verify (ledger integrity) ─────────────────────────────────────────────────

class TestVerify:

    def test_clean_history_verifies(self):
        with TempDir():
            build_linear_history("r", [
                ("create",    "Memory is not storage."),
                ("transcribe","Memory is not storage. A representation is not the thing represented."),
                ("edit",      "Memory is not storage: reconstruction."),
            ])
            ns  = make_ns(history="r")
            out = cprsh.cmd_verify(ns)
            assert out.kind == "continue"
            assert out.value["valid"] is True
            assert all(s["status"] == "✓" for s in out.value["steps"])

    def test_tampered_payload_fails(self):
        with TempDir():
            build_linear_history("r", [("create", "Memory is not storage.")])
            # Tamper with the stored hash
            hp = cprsh.history_path("r")
            entries = [json.loads(l) for l in hp.read_text().splitlines() if l.strip()]
            entries[0]["hash"] = "0" * 64
            hp.write_text("\n".join(json.dumps(e) for e in entries) + "\n")

            ns  = make_ns(history="r")
            out = cprsh.cmd_verify(ns)
            assert out.kind == "refuse"
            assert out.value["valid"] is False
            assert any("hash mismatch" in err
                       for s in out.value["steps"]
                       for err in s["errors"])

    def test_ledger_set_identity_enforced(self):
        """
        verify checks D_{t+1} = (D_t − L_t) ∪ G_t.
        Tampering with stored ledger.lost should be caught.
        """
        with TempDir():
            build_linear_history("r", [
                ("create", "Memory is not storage."),
                ("edit",   "Memory is not storage: reconstruction."),
            ])
            hp = cprsh.history_path("r")
            entries = [json.loads(l) for l in hp.read_text().splitlines() if l.strip()]
            # Corrupt ledger.lost on step 1
            entries[1]["ledger"]["lost"] = ["fabricated distinction."]
            hp.write_text("\n".join(json.dumps(e) for e in entries) + "\n")

            ns  = make_ns(history="r")
            out = cprsh.cmd_verify(ns)
            assert out.value["valid"] is False
            errs = " ".join(
                err for s in out.value["steps"] for err in s["errors"]
                if "warn:" not in err
            )
            assert "mismatch" in errs or "not in prior D" in errs

    def test_verify_reports_final_distinctions(self):
        with TempDir():
            build_linear_history("r", [
                ("create", "Memory is not storage. A label is not a trajectory."),
                ("edit",   "Memory is not storage: reconstruction."),
            ])
            ns  = make_ns(history="r")
            out = cprsh.cmd_verify(ns)
            assert "final_distinctions" in out.value
            # Should reflect the edit payload, not the create payload
            joined = " ".join(out.value["final_distinctions"])
            assert "reconstruction" in joined or "memory is not storage" in joined

    def test_cross_history_parent_is_warning_not_error(self):
        """Merge commits reference parents in other files; should warn, not fail."""
        with TempDir():
            # Use distinct payloads so the branch tip hash differs from main tip hash
            build_linear_history("main",   [("create", "Memory is not storage.")])
            build_linear_history("branch", [
                ("create", "Memory is not storage."),
                ("edit",   "Memory is not storage: reconstruction differs from retention."),
            ])
            main_hist   = cprsh.load_history("main")
            branch_hist = cprsh.load_history("branch")
            merge = cprsh.make_entry(
                op="merge",
                payload="Memory is not storage: reconstruction from history.",
                parents=[
                    cprsh.history_tip(main_hist)["hash"],
                    cprsh.history_tip(branch_hist)["hash"],   # not in main file
                ],
                ledger=cprsh.compute_ledger(
                    cprsh.history_tip(main_hist)["payload"],
                    "Memory is not storage: reconstruction from history.",
                ),
            )
            cprsh.append_history("main", merge)

            ns  = make_ns(history="main")
            out = cprsh.cmd_verify(ns)
            # Cross-history ref should warn but not invalidate
            assert out.value["valid"] is True
            merge_step = out.value["steps"][-1]
            assert merge_step["status"] == "⚠"
            assert any("warn:" in err for err in merge_step["errors"])


# ── admissibility policy ──────────────────────────────────────────────────────

class TestAdmissibilityPolicy:

    def test_max_loss_allows_within_budget(self):
        with TempDir():
            policy = {"max_loss": 2}
            record("r", "create",
                   "Memory is not storage. A label is not a trajectory.",
                   policy_dict=policy)
            out = record("r", "summarize",
                         "Memory is not storage.",
                         policy_dict=policy)
            # Loss = 1 (label...), within budget of 2
            assert out.kind == "continue"

    def test_max_loss_refuses_over_budget(self):
        with TempDir():
            policy = {"max_loss": 0}
            record("r", "create", "Memory is not storage.", policy_dict=policy)
            out = record("r", "summarize", "No distinctions here.", policy_dict=policy)
            assert out.kind == "refuse"
            assert "max_loss" in out.reason

    def test_refused_operation_enters_history_as_event(self):
        """
        Refused operations are stored as first-class events, not discarded.
        The history records what was tried and why it was stopped.
        """
        with TempDir():
            policy = {"max_loss": 0}
            record("r", "create", "Memory is not storage.", policy_dict=policy)
            record("r", "summarize", "No distinctions here.", policy_dict=policy)

            hist = cprsh.load_history("r")
            assert any(e["op"] == "refuse" for e in hist), (
                "refused operation must be stored as a refuse event in history"
            )

    def test_refused_event_preserves_reason(self):
        with TempDir():
            policy = {"max_loss": 0}
            record("r", "create", "Memory is not storage.", policy_dict=policy)
            record("r", "summarize", "No distinctions here.", policy_dict=policy)

            hist = cprsh.load_history("r")
            refuse_events = [e for e in hist if e["op"] == "refuse"]
            assert len(refuse_events) == 1
            assert "max_loss" in refuse_events[0].get("reason", "")

    def test_must_preserve_blocks_losing_core_distinction(self):
        with TempDir():
            policy = {"must_preserve": ["memory is not storage"]}
            record("r", "create",
                   "Memory is not storage. A label is not a trajectory.",
                   policy_dict=policy)
            out = record("r", "summarize",
                         "A label is not a trajectory.",  # drops memory/storage
                         policy_dict=policy)
            assert out.kind == "refuse"
            assert "must_preserve" in out.reason

    def test_must_preserve_allows_when_distinction_kept(self):
        with TempDir():
            policy = {"must_preserve": ["memory is not storage"]}
            record("r", "create",
                   "Memory is not storage. A label is not a trajectory.",
                   policy_dict=policy)
            out = record("r", "edit",
                         "Memory is not storage: it is reconstruction.",
                         policy_dict=policy)
            assert out.kind == "continue"

    def test_denied_ops_refuses_operation(self):
        with TempDir():
            policy = {"denied_ops": ["delete"]}
            record("r", "create", "Memory is not storage.", policy_dict=policy)
            out = record("r", "delete", ".", policy_dict=policy)
            assert out.kind == "refuse"
            assert "denied" in out.reason

    def test_refused_future_appears_in_reach(self):
        """
        Policy violations create refused branches visible via reach.
        This is the core design principle: failures are preserved, not erased.
        """
        with TempDir():
            policy = {"max_loss": 0}
            record("r", "create", "Memory is not storage.", policy_dict=policy)
            record("r", "summarize", "No distinctions here.", policy_dict=policy)

            ns  = make_ns(history="r")
            out = cprsh.cmd_reach(ns)
            assert len(out.value["blocked_futures"]) >= 1

    def test_history_continues_after_refused_operation(self):
        """
        After a refusal, subsequent operations that pass policy proceed normally.
        The refuse event is a branch, not a terminal state.
        """
        with TempDir():
            policy = {"max_loss": 0}
            record("r", "create", "Memory is not storage.", policy_dict=policy)
            # This should be refused
            record("r", "summarize", "No distinctions here.", policy_dict=policy)
            # This should succeed (same distinction count — no loss)
            out = record("r", "edit",
                         "Memory is not storage: reconstruction.",
                         policy_dict=policy)
            assert out.kind == "continue"


# ── branch and merge ──────────────────────────────────────────────────────────

class TestBranchAndMerge:

    def test_branch_creates_new_history_file(self):
        with TempDir():
            build_linear_history("main", [
                ("create", "Memory is not storage."),
                ("edit",   "Memory is not storage: reconstruction."),
            ])
            ns = make_ns(source="main", dest="branch", from_hash=None, force=False)
            cprsh.cmd_branch(ns)
            assert cprsh.history_path("branch").exists()

    def test_branch_inherits_ancestor_events(self):
        with TempDir():
            build_linear_history("main", [
                ("create",    "Memory is not storage."),
                ("transcribe","Memory is not storage. A label is not a trajectory."),
                ("edit",      "Memory is not storage: reconstruction."),
            ])
            ns = make_ns(source="main", dest="branch", from_hash=None, force=False)
            cprsh.cmd_branch(ns)
            branch_hist = cprsh.load_history("branch")
            main_hist   = cprsh.load_history("main")
            assert len(branch_hist) == len(main_hist)

    def test_branch_from_hash_truncates_correctly(self):
        with TempDir():
            build_linear_history("main", [
                ("create",    "Memory is not storage."),
                ("summarize", "Memory reconstructs."),
                ("edit",      "Memory is not storage: reconstruction."),
            ])
            main_hist    = cprsh.load_history("main")
            fork_hash    = main_hist[1]["hash"][:8]  # summarize step
            ns = make_ns(source="main", dest="branch",
                         from_hash=fork_hash, force=False)
            cprsh.cmd_branch(ns)
            branch_hist = cprsh.load_history("branch")
            assert len(branch_hist) == 2  # create + summarize only

    def test_branch_then_diverge(self):
        with TempDir():
            build_linear_history("main", [("create", "Memory is not storage.")])
            ns = make_ns(source="main", dest="branch", from_hash=None, force=False)
            cprsh.cmd_branch(ns)
            record("branch", "translate",
                   "Memory is not storage: reconstruction differs from retention.")
            record("main",   "edit",
                   "Memory is not storage: it reconstructs from history.")

            main_hist   = cprsh.load_history("main")
            branch_hist = cprsh.load_history("branch")
            assert main_hist[-1]["hash"] != branch_hist[-1]["hash"]

    def test_merge_creates_two_parent_commit(self):
        with TempDir():
            build_linear_history("main",   [("create", "Memory is not storage.")])
            build_linear_history("branch", [("create", "Memory is not storage.")])
            ns = make_ns(
                target="main", source="branch",
                payload="Memory is not storage: reconstruction.",
                file=None,
            )
            cprsh.cmd_merge(ns)
            hist  = cprsh.load_history("main")
            merge = hist[-1]
            assert merge["op"] == "merge"
            assert len(merge["parents"]) == 2

    def test_merge_commit_type_in_trace(self):
        with TempDir():
            build_linear_history("main",   [("create", "Memory is not storage.")])
            build_linear_history("branch", [("create", "Memory is not storage.")])
            ns = make_ns(target="main", source="branch",
                         payload="Memory is not storage.", file=None)
            cprsh.cmd_merge(ns)
            ns    = make_ns(history="main")
            chain = cprsh.cmd_trace(ns).value["chain"]
            assert chain[-1]["op_type"] == "merge"


# ── fiber ─────────────────────────────────────────────────────────────────────

class TestFiber:
    """
    Tests for π⁻¹(artifact): alternative histories reaching the same terminal hash.
    """

    def test_fiber_finds_alternative_history(self):
        with TempDir():
            TEXT = "Memory is not storage: reconstruction from history."
            build_linear_history("path_a", [("create", TEXT)])
            build_linear_history("path_b", [("create", "Notes."), ("edit", TEXT)])

            ns  = make_ns(history="path_a")
            out = cprsh.cmd_fiber(ns)
            assert out.value["fiber_count"] == 1
            fiber_paths = [f["history"] for f in out.value["fibers"]]
            assert any("path_b" in p for p in fiber_paths)

    def test_fiber_count_zero_when_unique(self):
        with TempDir():
            build_linear_history("only", [("create", "Memory is not storage.")])
            ns  = make_ns(history="only")
            out = cprsh.cmd_fiber(ns)
            assert out.value["fiber_count"] == 0

    def test_fiber_reports_trajectory_ops(self):
        with TempDir():
            TEXT = "Memory is not storage."
            build_linear_history("short", [("create", TEXT)])
            build_linear_history("long",  [
                ("create",    "Draft."),
                ("transcribe","Memory is not storage."),
                ("edit",      TEXT),
            ])
            ns     = make_ns(history="short")
            fibers = cprsh.cmd_fiber(ns).value["fibers"]
            if fibers:
                assert "ops" in fibers[0]

    def test_same_text_different_paths_are_fibers(self):
        """
        Two histories reaching the same artifact hash are members of π⁻¹(artifact).
        This is the direct executable version of Chapter 1.
        """
        with TempDir():
            ARTIFACT = "Memory is not storage: it is reconstruction from history."
            # Path A: direct
            build_linear_history("direct", [("create", ARTIFACT)])
            # Path B: indirect via summarize then edit
            build_linear_history("indirect", [
                ("create",    "Memory is not storage. History precedes state."),
                ("summarize", "State follows history."),
                ("edit",      ARTIFACT),
            ])
            ns  = make_ns(history="direct")
            out = cprsh.cmd_fiber(ns)
            assert out.value["fiber_count"] == 1, (
                "indirect history must appear as a fiber of direct history"
            )


# ── why ───────────────────────────────────────────────────────────────────────

class TestWhy:

    def test_why_produces_narrative(self):
        with TempDir():
            build_linear_history("r", [
                ("create", "Memory is not storage."),
                ("edit",   "Memory is not storage: reconstruction."),
            ])
            ns  = make_ns(history="r")
            out = cprsh.cmd_why(ns)
            assert out.kind == "continue"
            assert "narrative" in out.value
            assert "create" in out.value["narrative"]

    def test_why_shows_refused_as_blocked(self):
        with TempDir():
            build_linear_history("r", [("create", "Memory is not storage.")])
            refuse_entry = cprsh.make_entry(
                op="refuse", payload="bad", parents=[],
                ledger=cprsh.compute_ledger("", "bad"), reason="test refuse"
            )
            cprsh.append_history("r", refuse_entry)
            ns  = make_ns(history="r")
            out = cprsh.cmd_why(ns)
            assert out.value["refused_count"] == 1
            assert "REFUSED" in out.value["narrative"]

    def test_why_net_gain_loss_correct(self):
        with TempDir():
            build_linear_history("r", [
                ("create",    "Memory is not storage. A label is not a trajectory."),
                ("summarize", "Memory is not storage."),  # loses 1
                ("edit",      "Memory is not storage: reconstruction."),  # gains 0, keeps 1
            ])
            ns  = make_ns(history="r")
            out = cprsh.cmd_why(ns)
            # total_gain: 2 gained at create, 0 elsewhere = 2
            # total_loss: 1 at summarize = 1
            assert out.value["total_gain"] >= 2
            assert out.value["total_loss"] >= 1

    def test_why_explanation_steps_match_depth(self):
        with TempDir():
            steps = [
                ("create",    "Memory is not storage."),
                ("transcribe","Memory is not storage. A representation is not the thing represented."),
                ("edit",      "Memory is not storage: reconstruction."),
            ]
            build_linear_history("r", steps)
            ns  = make_ns(history="r")
            out = cprsh.cmd_why(ns)
            assert len(out.value["explanation"]) == len(steps)


# ── snapshot ──────────────────────────────────────────────────────────────────

class TestSnapshot:

    def test_snapshot_has_required_fields(self):
        with TempDir():
            build_linear_history("r", [("create", "Memory is not storage.")])
            ns  = make_ns(history="r", output=None)
            out = cprsh.cmd_snapshot(ns)
            assert out.kind == "continue"
            v = out.value
            for field in ["state_hash","distinctions","reachable_futures",
                          "blocked_futures","reachability_score","refused_count"]:
                assert field in v, f"snapshot missing field: {field}"

    def test_snapshot_state_hash_matches_history_tip(self):
        with TempDir():
            build_linear_history("r", [
                ("create", "Memory is not storage."),
                ("edit",   "Memory is not storage: reconstruction."),
            ])
            ns   = make_ns(history="r", output=None)
            snap = cprsh.cmd_snapshot(ns).value
            hist = cprsh.load_history("r")
            # Tip might be the edit; state_hash should match the last non-refuse event
            non_refuse = [e for e in hist if e["op"] != "refuse"]
            assert snap["state_hash"] == non_refuse[-1]["hash"]

    def test_snapshot_refused_count_correct(self):
        with TempDir():
            build_linear_history("r", [("create", "Memory is not storage.")])
            for _ in range(3):
                refuse_entry = cprsh.make_entry(
                    op="refuse", payload="x", parents=[],
                    ledger=cprsh.compute_ledger("","x"), reason="test"
                )
                cprsh.append_history("r", refuse_entry)
            ns  = make_ns(history="r", output=None)
            out = cprsh.cmd_snapshot(ns)
            assert out.value["refused_count"] == 3

    def test_snapshot_writes_file(self):
        with TempDir() as tmp:
            build_linear_history("r", [("create", "Memory is not storage.")])
            out_path = str(tmp / "snap.json")
            ns  = make_ns(history="r", output=out_path)
            cprsh.cmd_snapshot(ns)
            assert Path(out_path).exists()
            data = json.loads(Path(out_path).read_text())
            assert "state_hash" in data

    def test_snapshot_reachability_score_one_for_clean_history(self):
        with TempDir():
            build_linear_history("r", [
                ("create", "Memory is not storage."),
                ("edit",   "Memory is not storage: reconstruction."),
            ])
            ns  = make_ns(history="r", output=None)
            out = cprsh.cmd_snapshot(ns)
            assert out.value["reachability_score"] == 1.0

    def test_snapshot_blocked_futures_nonempty_after_refuse(self):
        with TempDir():
            build_linear_history("r", [("create", "Memory is not storage.")])
            hist = cprsh.load_history("r")
            tip  = cprsh.history_tip(hist)
            refuse_entry = cprsh.make_entry(
                op="refuse", payload="bad", parents=[tip["hash"]],
                ledger=cprsh.compute_ledger(tip["payload"], "bad"),
                reason="test"
            )
            cprsh.append_history("r", refuse_entry)
            ns  = make_ns(history="r", output=None)
            out = cprsh.cmd_snapshot(ns)
            assert len(out.value["blocked_futures"]) == 1


# ── graph reachability (CPR theorems) ─────────────────────────────────────────

class TestGraphReachability:

    def test_suggest_repair_returns_candidates(self):
        with TempDir():
            import json, pathlib
            g = {
                "nodes": ["a","b","c"],
                "edges": [["a","b"],["b","c"]],
                "blocked_edges": [["a","b"]],
                "start": "a",
            }
            p = pathlib.Path("g.json")
            p.write_text(json.dumps(g))
            ns  = make_ns(file="g.json", top=5)
            out = cprsh.cmd_suggest_repair(ns)
            assert out.kind == "continue"
            assert len(out.value["repair_candidates"]) >= 1

    def test_suggest_repair_candidates_ordered_by_gain(self):
        with TempDir():
            import json, pathlib
            g = {
                "nodes": ["a","b","c","d"],
                "edges": [["a","b"],["b","c"],["c","d"]],
                "blocked_edges": [["a","b"]],
                "start": "a",
            }
            p = pathlib.Path("g.json")
            p.write_text(json.dumps(g))
            ns       = make_ns(file="g.json", top=10)
            out      = cprsh.cmd_suggest_repair(ns)
            gains    = [c["reachability_gain"] for c in out.value["repair_candidates"]]
            assert gains == sorted(gains, reverse=True)

    def test_health_delta_nonnegative_after_repair(self):
        with TempDir():
            import json, pathlib
            g = {
                "nodes": ["a","b","c"],
                "edges": [["a","b"],["b","c"]],
                "blocked_edges": [["b","c"]],
                "start": "a",
            }
            p = pathlib.Path("g.json")
            p.write_text(json.dumps(g))
            ns  = make_ns(file="g.json")
            out = cprsh.cmd_health(ns)
            assert out.value["delta"] >= 0, "repair must never decrease health"


# ── pipeline composability ────────────────────────────────────────────────────

class TestPipelineComposability:
    """
    Tests for collapse | refuse as Unix filter.
    These test that the composable refuse works as an execution primitive.
    """

    def test_refuse_detects_distinction_loss(self):
        original  = "Memory is not storage. A label is not a trajectory."
        projected = "Memory reconstructs."
        ledger = cprsh.compute_ledger(original, projected)
        assert ledger["loss"] > 0

    def test_refuse_passes_when_no_loss(self):
        text      = "Memory is not storage."
        projected = "Memory is not storage: it reconstructs."
        ledger = cprsh.compute_ledger(text, projected)
        # New phrasing — may gain, not lose
        # The key assertion: no loss of the original distinction
        original_d  = cprsh.extract_distinctions(text)
        projected_d = cprsh.extract_distinctions(projected)
        lost = original_d - projected_d
        # This projection may or may not lose depending on exact phrasing
        # The test verifies the ledger reflects the truth
        assert ledger["loss"] == len(lost)

    def test_distinction_loss_is_measurable(self):
        """
        Distinction loss has a concrete scalar value that can be compared
        against a budget. This is CLIO constraint made executable.
        """
        text   = "Memory is not storage. A label is not a trajectory. A representation is not the thing represented."
        lossy  = "Memory reconstructs."
        ledger = cprsh.compute_ledger(text, lossy)
        assert ledger["loss"] == 3  # all three distinctions lost
        assert ledger["count_before"] == 3
        assert ledger["count_after"]  == 0
