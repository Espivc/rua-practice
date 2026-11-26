"""Checks teaching with photos and answering by pointing, end to end (simulator, about 2 minutes).

    ./start.sh sorting                      # in one terminal, wait for READY
    uv run python studies/point_check.py

1. A simulated hand sorts two parts between BEFORE and AFTER (teach-photos --simulate-hand);
   the judge then puts a reject and a part with a mark never seen before in NEW PARTS.
2. The job runs (stand-in brain). When the robot asks about the unknown part, nobody types:
   the simulated hand points at that part, then at the reject tray.
Passes if the answer came by pointing and every part ends where the rule and the answer say.
"""

import asyncio
import json
import queue
import sys
import threading
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from showme.agent import run_job
from showme.table import load_table
from showme.teach_photos import teach_photos

SIM = "http://127.0.0.1:8800"


def call(path: str, body: dict | None = None) -> dict:
    request = urllib.request.Request(SIM + path, method="POST" if body is not None else "GET",
                                     data=json.dumps(body).encode() if body is not None else None)
    return json.load(urllib.request.urlopen(request, timeout=10))


async def main() -> int:
    call("/reset", {})
    record = await teach_photos("sim", simulate_hand=True)
    if record is None:
        return 1
    answers: queue.Queue = queue.Queue()
    asked = threading.Event()
    heard: list[str] = []

    def ask(question: str) -> str:  # nobody types: wait for the pointing answer
        print(f"[robot asks] {question}", flush=True)
        asked.set()
        heard.append(answers.get(timeout=60))
        return heard[-1]

    async def point() -> None:
        await asyncio.to_thread(asked.wait, 300)
        await asyncio.sleep(2)  # the robot parks and takes its still picture first
        state = call("/state")
        odd, tray = state["blocks"]["odd"]["xy"], state["tray"]["xy"]
        for tip in (odd, tray):
            call("/hand", {"tip": tip})
            await asyncio.sleep(2.5)  # held still: a point
        call("/hand", {"tip": None})

    pointer = asyncio.create_task(point())
    summary = await run_job(record, "sim", fake=True, ask_human=ask, page=False, answers=answers)
    await pointer
    blocks = call("/state")["blocks"]
    table = load_table()
    ok_x, ok_y = table["ok_zone"]["xy"]
    placed = {n: ("tray" if b["in_tray"] else "OK" if abs(b["xy"][0] - ok_x) < 0.06 and abs(b["xy"][1] - ok_y) < 0.03 else "?")
              for n, b in blocks.items() if b["xy"][0] < 1}
    print(f"\nAnswer: {heard[-1] if heard else '(none)'}\nWhere the parts ended: {placed}")
    ok = (bool(heard) and heard[-1].startswith("(answered by pointing)") and "reject tray" in heard[-1]
          and placed.get("odd") == "tray" and placed.get("reject2") == "tray" and summary["finished"])
    print("Teaching with photos and pointing work." if ok else "FAILED: see above.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
