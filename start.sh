#!/bin/bash
# Start the RUA station and the MuJoCo panel simulator together, in the right order,
# and only report READY once the station is actually getting feedback from the arm.
cd "$(dirname "$0")"
pkill -f "rua serve"; pkill -f hebbian-robot-use-media; pkill -f "python sim.py"; sleep 1
rm -rf /tmp/rua-station && mkdir -p /tmp/rua-station logs
setsid nohup uv run rua serve --profile so101-socket --work-directory /tmp/rua-station > logs/station.log 2>&1 &
sleep 3
setsid nohup uv run python sim.py > logs/sim.log 2>&1 &
for i in $(seq 1 40); do
  sleep 1
  if curl -s 127.0.0.1:8792/state | grep -q '"mode":"disabled"'; then
    echo "READY: station + simulator running. Live view: http://127.0.0.1:8800/live"
    exit 0
  fi
done
echo "NOT READY after 40 s. Last lines of the logs:"
tail -5 logs/station.log
tail -15 logs/sim.log
exit 1
