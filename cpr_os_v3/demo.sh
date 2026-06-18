#!/usr/bin/env bash
# cprsh v0.3 demo — history-native runtime
set -e
cd "$(dirname "$0")"
PY="python3 cprsh.py"
HR="════════════════════════════════════════"

echo "$HR"
echo " INIT"
echo "$HR"
$PY init

echo
echo "$HR"
echo " POP — distinctions as a set"
echo "$HR"
$PY pop examples/sample.txt

echo
echo "$HR"
echo " COLLAPSE — distinction ledger"
echo "$HR"
$PY collapse examples/sample.txt --top 10

echo
echo "$HR"
echo " SDIFF — semantic diff between two files"
echo "$HR"
$PY sdiff examples/sample.txt examples/sample_summary.txt

echo
echo "$HR"
echo " GRAPH — reachability (blocked edge matters)"
echo "$HR"
$PY graph examples/tasks.json

echo
echo "$HR"
echo " HEALTH — 0.875 before repair"
echo "$HR"
$PY health examples/tasks.json

echo
echo "$HR"
echo " SUGGEST-REPAIR — repair as search, not action"
echo "$HR"
$PY suggest-repair examples/tasks.json

echo
echo "$HR"
echo " REPAIR"
echo "$HR"
$PY repair examples/tasks.json -o examples/repaired_tasks.json

# ── Build history (no policy yet) ────────────────────────────────────────────

echo
echo "$HR"
echo " BUILD HISTORY (4 steps)"
echo "$HR"
rm -f examples/report.history examples/report_alt.history examples/report_branch.history examples/report.policy

$PY record examples/report --op create \
    --text "Memory is not storage. Memory is reconstruction from compressed history. A representation is not the thing represented. A label is not a trajectory."

$PY record examples/report --op transcribe \
    --text "Memory is not storage. Memory is reconstruction. A representation is not the thing represented. Constraint shapes possibility. Reachability is what remains available."

$PY record examples/report --op summarize \
    --text "Memory is reconstruction. Representation differs from the world. Reachability is constrained availability."

$PY record examples/report --op edit \
    --text "Memory is not storage: it is reconstruction from compressed history. A representation is not the thing represented. Reachability is what remains available after constraint."

echo
echo "$HR"
echo " STATE — reconstruct artifact"
echo "$HR"
$PY state examples/report

echo
echo "$HR"
echo " TRACE — the DAG is the program"
echo "$HR"
$PY trace examples/report

echo
echo "$HR"
echo " VERIFY — replay and validate history"
echo "$HR"
$PY verify examples/report

echo
echo "$HR"
echo " REACH — reachability as runtime object"
echo "$HR"
$PY reach examples/report

# ── Branch and merge ─────────────────────────────────────────────────────────

echo
echo "$HR"
echo " BRANCH — fork from summarize step"
echo "$HR"
SUMMARIZE_HASH=$(python3 -c "
import json, pathlib
hist = [json.loads(l) for l in pathlib.Path('examples/report.history').read_text().splitlines() if l.strip()]
for e in hist:
    if 'parent' in e and 'parents' not in e:
        e['parents'] = [e.pop('parent')] if e['parent'] else []
# step 2 is summarize
print(hist[2]['hash'][:8])
")
echo "  Fork point (summarize): $SUMMARIZE_HASH"
$PY branch examples/report examples/report_branch --from-hash "$SUMMARIZE_HASH" --force

$PY record examples/report_branch --op translate \
    --text "Memory is not storage: reconstruction differs from retention. A representation cannot be the thing it represents. Availability under constraint defines reachability."

echo
echo "$HR"
echo " TRACE — branch trajectory"
echo "$HR"
$PY trace examples/report_branch

echo
echo "$HR"
echo " MERGE — converge trajectories"
echo "$HR"
$PY merge examples/report examples/report_branch \
    --payload "Memory is not storage: it is reconstruction from compressed history. A representation is not the thing represented. Reachability is what remains available after constraint."

echo
echo "$HR"
echo " TRACE — after merge (merge commit type visible)"
echo "$HR"
$PY trace examples/report

# ── Admissibility policy ──────────────────────────────────────────────────────

echo
echo "$HR"
echo " ADMISSIBILITY POLICY"
echo "  Installing report.policy: max_loss=1, must_preserve=[memory is not storage]"
echo "  Testing: record summarize that loses 2 distinctions (should REFUSE)"
echo "$HR"
cp examples/report.policy.example examples/report.policy
set +e
$PY record examples/report --op summarize \
    --text "Representation differs from world. Reachability is constrained."
set -e
rm -f examples/report.policy
echo "  → Refuse event entered history; violation recorded as first-class event."

echo
echo "$HR"
echo " REACH — after refused summarize"
echo "  (blocked_futures now contains the refused trajectory)"
echo "$HR"
$PY reach examples/report

echo
echo "$HR"
echo " VERIFY — full history including refuse event"
echo "$HR"
$PY verify examples/report

# ── Fibers ────────────────────────────────────────────────────────────────────

echo
echo "$HR"
echo " WHY — explanatory walkthrough of the history"
echo "$HR"
$PY why examples/report

echo
echo "$HR"
echo " FIBER — alternative trajectories to same artifact"
echo "$HR"
FINAL="Memory is not storage: it is reconstruction from compressed history. A representation is not the thing represented. Reachability is what remains available after constraint."
rm -f examples/report_alt.history
$PY record examples/report_alt --op create \
    --text "Raw notes: memory ≠ storage. Representation ≠ world. Reachability = availability under constraint."
$PY record examples/report_alt --op edit --text "$FINAL"
$PY fiber examples/report

# ── Pipeline ──────────────────────────────────────────────────────────────────

echo
echo "$HR"
echo " PIPELINE: collapse | refuse  (composable)"
echo "$HR"
cat examples/sample.txt \
    | $PY collapse - --top 5 2>/dev/null \
    | $PY refuse - --against examples/sample.txt \
    || echo "  EXIT 2: pipeline halted by REFUSE"

echo
echo "$HR"
echo " EVENT LOG (tail 3)"
echo "$HR"
$PY log --tail 3
