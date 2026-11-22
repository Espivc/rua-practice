#!/bin/bash
# Start the RUA station and a MuJoCo simulator together, in the right order,
# and only report READY once the station is actually getting feedback from the arm.
#
#   ./start.sh          pump-panel simulator (sim.py)
#   ./start.sh show     "Show me once" simulator: three blocks and the tray (show_sim.py)
#   ./start.sh sorting  "Show me once" simulator: the parts-sorting demo job
#
# Works on macOS and on Linux/WSL. Logs go to logs/station.log and logs/sim.log.
cd "$(dirname "$0")"
MODE="${1:-panel}"; shift 2>/dev/null
EXTRA="$*"   # anything after the mode goes to the simulator, e.g. --arm-misplaced 0.008,-0.006
case "$MODE" in
  panel) SIM=sim.py ;;
  show) SIM=show_sim.py ;;
  sorting) SIM="show_sim.py --scene sorting" ;;
  *) echo "usage: ./start.sh [panel|show|sorting]"; exit 1 ;;
esac

pkill -f "rua serve"; pkill -f hebbian-robot-use-media; pkill -f "python sim.py"; pkill -f "python show_sim.py"; sleep 1
rm -rf /tmp/rua-station && mkdir -p /tmp/rua-station logs

# setsid keeps the processes alive after this script exits on Linux; macOS has no setsid.
background() { if command -v setsid >/dev/null; then setsid nohup "$@"; else nohup "$@"; fi; }
background uv run rua serve --profile so101-socket --work-directory /tmp/rua-station > logs/station.log 2>&1 &
sleep 3
background uv run python $SIM $EXTRA > logs/sim.log 2>&1 &

for i in $(seq 1 40); do
  sleep 1
  if curl -s 127.0.0.1:8792/state | grep -q '"mode":"disabled"'; then
    echo "READY: station + $SIM running. Live view: http://127.0.0.1:8800/live"
    exit 0
  fi
done
echo "NOT READY after 40 s. Last lines of the logs:"
tail -5 logs/station.log
tail -15 logs/sim.log
exit 1
