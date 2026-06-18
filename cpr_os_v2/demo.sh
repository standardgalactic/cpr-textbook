#!/usr/bin/env bash
# CPR-OS v0.2 demo
set -e
cd "$(dirname "$0")"

PY="python3 cprsh.py"

# ── v0.1 sanity checks ───────────────────────────────────────────────────────

echo "════════════════════════════════════════"
echo " INIT"
echo "════════════════════════════════════════"
$PY init

echo
echo "════════════════════════════════════════"
echo " POP — extract distinctions"
echo "════════════════════════════════════════"
$PY pop examples/sample.txt

echo
echo "════════════════════════════════════════"
echo " COLLAPSE — lossy projection with budget"
echo "════════════════════════════════════════"
$PY collapse examples/sample.txt --top 10

echo
echo "════════════════════════════════════════"
echo " COLLAPSE with --max-loss 0 (should REFUSE)"
echo "════════════════════════════════════════"
$PY collapse examples/sample.txt --top 10 --max-loss 0 || true

echo
echo "════════════════════════════════════════"
echo " REFUSE — file mode"
echo "════════════════════════════════════════"
$PY refuse examples/sample_summary.txt examples/sample.txt || true

echo
echo "════════════════════════════════════════"
echo " GRAPH — reachability (blocked edge now matters)"
echo "════════════════════════════════════════"
$PY graph examples/tasks.json

echo
echo "════════════════════════════════════════"
echo " HEALTH"
echo "════════════════════════════════════════"
$PY health examples/tasks.json

echo
echo "════════════════════════════════════════"
echo " REPAIR — restores reachability"
echo "════════════════════════════════════════"
$PY repair examples/tasks.json -o examples/repaired_tasks.json

# ── v0.2: histories as first-class objects ───────────────────────────────────

echo
echo "════════════════════════════════════════"
echo " RECORD — build a history chain"
echo "════════════════════════════════════════"
rm -f examples/report.history

$PY record examples/report --op create \
    --text "Memory is not storage. Memory is reconstruction from compressed history. A representation is not the thing represented. A label is not a trajectory."

$PY record examples/report --op transcribe \
    --text "Memory is not storage. Memory is reconstruction. Representation is not the thing represented. A label differs from a trajectory. Constraint shapes possibility. Reachability is what remains available."

$PY record examples/report --op summarize \
    --text "Memory is reconstruction. Representation differs from the world. Reachability is constrained availability."

$PY record examples/report --op edit \
    --text "Memory is not storage: it is reconstruction from compressed history. A representation is not the thing represented. Reachability is what remains available after constraint."

echo
echo "════════════════════════════════════════"
echo " STATE — reconstruct current artifact"
echo "════════════════════════════════════════"
$PY state examples/report

echo
echo "════════════════════════════════════════"
echo " TRACE — the chain IS the program"
echo "════════════════════════════════════════"
$PY trace examples/report

echo
echo "════════════════════════════════════════"
echo " FIBER — alternative trajectories"
echo "  (build a second history reaching same artifact)"
echo "════════════════════════════════════════"
# Build an alternative history that reaches the same terminal text
FINAL_TEXT="Memory is not storage: it is reconstruction from compressed history. A representation is not the thing represented. Reachability is what remains available after constraint."

rm -f examples/report_alt.history
$PY record examples/report_alt --op create \
    --text "Raw notes: memory ≠ storage. representation ≠ world. reachability = availability under constraint."
$PY record examples/report_alt --op edit \
    --text "$FINAL_TEXT"

echo "  (report_alt reaches same artifact via different path)"
$PY fiber examples/report

echo
echo "════════════════════════════════════════"
echo " PIPELINE: collapse | refuse"
echo "  (composable refuse as Unix filter)"
echo "════════════════════════════════════════"
echo "  → piping sample.txt through collapse then refuse --against original:"
cat examples/sample.txt \
    | $PY collapse - --top 5 2>/dev/null \
    | $PY refuse - --against examples/sample.txt \
    || echo "  EXIT 2: pipeline halted by REFUSE"

echo
echo "════════════════════════════════════════"
echo " EVENT LOG (tail 3)"
echo "════════════════════════════════════════"
$PY log --tail 3
