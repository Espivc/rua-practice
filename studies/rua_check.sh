#!/usr/bin/env bash
# After updating RUA (or on a new machine): checks everything of ours that talks to RUA, in
# the simulator, in about 5 minutes. Needs nothing plugged in and no Gemini key.
#   ./studies/rua_check.sh
set -u
cd "$(dirname "$0")/.."
uv sync --locked -q
mkdir -p records
echo "RUA $(uv run python -c 'import importlib.metadata as m; print(m.version("hebbian-rua"))')"
./start.sh sorting > records/rua_check_sim.log 2>&1 &
for _ in $(seq 1 60); do grep -q READY records/rua_check_sim.log 2>/dev/null && break; sleep 2; done
grep -q READY records/rua_check_sim.log || { echo "The simulator didn't start: see records/rua_check_sim.log"; exit 1; }
failed=0
run() { echo; echo "== $1"; shift; "$@" || failed=1; }
run "Reach: every point of the work zone" uv run python studies/reach_check.py
run "Hand streaming (teaching by hand)" uv run python studies/stream_check.py
run "Pick and place" uv run python show_me_once.py pick-test
run "Whole job, 3 random tables" uv run python show_me_once.py eval --runs 3 --fake-gemini --fake-brain
echo
if [ "$failed" = 0 ]; then echo "All RUA checks passed."; else echo "Some RUA checks FAILED: see above."; fi
echo "The simulator is still running; ./start.sh show restarts it, or close this terminal."
exit $failed
