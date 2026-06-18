#!/usr/bin/env bash
set -e

echo "== init =="
python3 cprsh.py init

echo
echo "== POP: extract distinctions =="
python3 cprsh.py pop examples/sample.txt

echo
echo "== COLLAPSE: lossy word projection =="
python3 cprsh.py collapse examples/sample.txt --top 10

echo
echo "== REFUSE: compare bad summary to original =="
python3 cprsh.py refuse examples/sample_summary.txt examples/sample.txt || true

echo
echo "== REACHABILITY GRAPH =="
python3 cprsh.py graph examples/tasks.json

echo
echo "== HEALTH =="
python3 cprsh.py health examples/tasks.json

echo
echo "== REPAIR =="
python3 cprsh.py repair examples/tasks.json -o examples/repaired_tasks.json

echo
echo "== EVENT LOG TAIL =="
python3 cprsh.py log --tail 5
