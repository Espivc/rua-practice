"""The agent: an AI model does the job itself by writing short Python cells against `robo`.

The design follows PyRUA-Lean (DAGroup-PKU, Apache-2.0): rather than one tool call per move,
the model writes a small Python cell; we run it; the printed output, any error and the newest
photo go back to the model; it writes the next cell, until it calls robo.done(). The cells can
loop and retry, so a whole job takes few model calls.

The model only ever gets `robo` (our tested skills, each with reach checks), a few safe
builtins and `math`. It never moves motors directly.

Which model ("the brain") is chosen in .env, through the OpenAI-compatible chat API that
Gemini, OpenRouter and a local vLLM all speak:

    AGENT_BASE_URL   default: Gemini's  https://generativelanguage.googleapis.com/v1beta/openai
                     OpenRouter:        https://openrouter.ai/api/v1
                     your own vLLM:     http://<host>:8000/v1
    AGENT_MODEL      default: GEMINI_MODEL, else gemini-4-argon
    AGENT_API_KEY    default: GEMINI_API_KEY (leave empty for a local vLLM without a key)

--fake-brain uses a scripted stand-in instead of a model (simulator only), to test the
tools and the loop without any key.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import io
import json
import math
import os
import re
import time
import traceback
import urllib.request
from datetime import datetime
from pathlib import Path

import numpy as np
from hebbian_rua.client.environment import load_environment
from PIL import Image

from showme.camera import OverheadCamera
from showme.gemini import MODEL_DEFAULT, _blob, _mark, last_demo
from showme.skills import Robot, SkillError
from showme.table import TableMap, load_table

MAX_TURNS = 20
CELL_TIMEOUT_S = 120
MAX_MISSES = 3        # misses at one spot before the agent must ask or move on
MISS_SPOT_M = 0.02    # "the same spot" = within about 2 cm
STUCK_TURNS = 3       # the same error this many turns in a row = stuck

SYSTEM_PROMPT = """You control a real SO-101 robot arm above a table by writing Python.

Every reply: one or two short lines of thinking, then exactly one ```python``` code block.
We run the block and send back what it printed, any error, and the newest photo.

You have one object, `robo`:
- robo.look() -> takes an overhead photo; you see it in the next message. The arm moves out
  of the way first. Returns the photo size as (width, height).
- robo.to_table(y, x, height=0.04) -> (X, Y) in metres. Converts a point in the NEWEST photo,
  given as y, x on a 0-1000 scale (0, 0 = top-left corner of the photo), to a table position.
  `height` is how high that point is above the table: 0.04 for the top of a 4 cm part,
  0 for a spot on the mat or the floor of a low tray.
- robo.pick_at(X, Y) -> True if it is now holding something, False if it missed (the gripper
  closed on nothing and has reopened). Point at the CENTRE of the part's top face.
- robo.place_at(X, Y) -> puts down what it holds at that table position.
- robo.ask_human(question) -> asks the person at the table; returns their answer as text.
  Ask one clear question, e.g. "This part has a blue sticker I have not seen before:
  should it go on the OK square or in the reject tray?"
- robo.done(summary) -> ends the job. Call it only when a fresh photo shows the job is done.

Rules:
- The arm can only reach X 0.13 to 0.23 and Y -0.13 to 0.13 (metres). Outside that the
  tools refuse with an error; do not try to work around it.
- Photo directions: the arm's base is at the bottom of the photo. Up in the photo is +X
  (away from the arm); left in the photo is +Y.
- print() what you want to know; printed text comes back to you. Always print what
  pick_at returns. When you are confident, do several steps in one cell (for example: pick,
  check it is holding, place); each model call is slow, so fewer, fuller cells are better.
- pick_at and place_at check themselves: after a miss or a placement a fresh photo comes back
  automatically. Use it: if a part did not land where you meant, pick it up again and fix it.
- After 3 misses at one spot, pick_at refuses there: ask the person or move on.
- If you are unsure what the job means, where something goes, or something unexpected is
  in the way, use robo.ask_human. Never guess when a wrong move could break something.
- You may only use robo, math, and basic Python (no imports, no files)."""

SAFE_BUILTINS = {name: __builtins__[name] if isinstance(__builtins__, dict) else getattr(__builtins__, name)
                 for name in ("abs", "all", "any", "bool", "dict", "enumerate", "float", "int", "isinstance",
                              "len", "list", "max", "min", "print", "range", "round", "sorted", "str", "sum",
                              "tuple", "zip", "Exception", "ValueError", "RuntimeError")}


class JobDone(Exception):
    """Raised by robo.done() to end the cell and the job."""


class Robo:
    """What the model sees. Every method is synchronous for the model and runs our async skills
    on the robot's event loop."""

    def __init__(self, robot: Robot, camera: OverheadCamera, loop: asyncio.AbstractEventLoop,
                 folder: Path, ask_human=None) -> None:
        self._robot, self._camera, self._loop, self._folder = robot, camera, loop, folder
        self._ask_human = ask_human
        self.photo: bytes | None = None
        self._map: TableMap | None = None
        self._size = (0, 0)
        self.photos_taken = 0
        self.summary: str | None = None
        self.log: list[str] = []
        self.misses: dict[tuple[int, int], int] = {}
        self.stats = {"picks": 0, "misses": 0, "places": 0, "questions": 0}

    def _run(self, coro):
        return asyncio.run_coroutine_threadsafe(coro, self._loop).result(timeout=CELL_TIMEOUT_S)

    def look(self):
        async def snap():
            await self._robot.park()
            return await self._camera.jpeg()
        self.photo = self._run(snap())
        rgb = np.array(Image.open(io.BytesIO(self.photo)).convert("RGB"))
        self._map = TableMap.from_image(rgb, self._robot.table)
        self._size = (rgb.shape[1], rgb.shape[0])
        self.photos_taken += 1
        (self._folder / f"photo_{self.photos_taken}.jpg").write_bytes(self.photo)
        self.log.append(f"look -> photo {self.photos_taken}")
        return self._size

    def to_table(self, y, x, height=0.04):
        if self._map is None:
            raise RuntimeError("Call robo.look() first: positions come from the newest photo.")
        X, Y = self._map.point_to_table([float(y), float(x)], float(height))
        return round(X, 3), round(Y, 3)

    def pick_at(self, X, Y):
        """Self-checking pick: a miss takes a fresh photo at once, and the third miss at the
        same spot tells the model to stop trying there (ask the person or move on)."""
        spot = (round(float(X) / MISS_SPOT_M), round(float(Y) / MISS_SPOT_M))
        if self.misses.get(spot, 0) >= MAX_MISSES:
            print(f"pick_at({X:.3f}, {Y:.3f}) refused: already missed {MAX_MISSES} times here. "
                  "Ask the person with robo.ask_human, or move on to another part.")
            return False
        try:
            self._run(self._robot.pick_at(float(X), float(Y)))
        except SkillError as error:
            if not str(error).startswith("missed"):
                raise
            self.misses[spot] = self.misses.get(spot, 0) + 1
            self.stats["misses"] += 1
            self.log.append(f"pick_at({X:.3f}, {Y:.3f}) -> missed ({self.misses[spot]} at this spot)")
            self.look()
            print(f"pick_at({X:.3f}, {Y:.3f}) missed: the gripper closed on nothing "
                  f"(miss {self.misses[spot]} of {MAX_MISSES} here). A fresh photo is attached: "
                  "find the part's centre again before retrying.")
            return False
        self.stats["picks"] += 1
        self.log.append(f"pick_at({X:.3f}, {Y:.3f}) -> holding")
        return True

    def place_at(self, X, Y):
        """Self-checking place: puts the part down, then takes a photo so the model can see
        where it really landed."""
        self._run(self._robot.drop_at(float(X), float(Y)))
        self.stats["places"] += 1
        self.log.append(f"place_at({X:.3f}, {Y:.3f})")
        self.look()
        print(f"placed at ({X:.3f}, {Y:.3f}); a fresh photo is attached: check it landed where you meant.")

    def ask_human(self, question):
        self.stats["questions"] += 1
        self.log.append(f"ask_human: {question}")
        answer = str(self._ask_human(str(question)))
        self.log.append(f"  answer: {answer}")
        return answer

    def done(self, summary=""):
        self.summary = str(summary)
        raise JobDone(self.summary)

    # simulator-only helpers for the scripted stand-in brain (never shown to a model)
    def _fake_parts(self):
        """Parts on the table that are not yet sorted, with their sticker, from the simulator."""
        s = json.load(urllib.request.urlopen("http://127.0.0.1:8800/state", timeout=5))
        return [(name, b["xy"], b["mark"]) for name, b in s["blocks"].items()
                if b["on_table"] and not b["in_ok"] and not b["in_tray"]], s["ok_zone"]["xy"], s["tray"]["xy"]

    def _fake_find(self, colour):
        rgb = np.array(Image.open(io.BytesIO(self.photo)).convert("RGB"))
        found = _blob(rgb, colour)
        if found is None:
            return None
        h, w = rgb.shape[:2]
        return round(found[0] / h * 1000), round(found[1] / w * 1000)


PRIVATE = re.compile(r"(\._|__|\bimport\b|\bexec\b|\beval\b|\bopen\b|\bgetattr\b)")


def run_cell(code: str, robo: Robo, trusted: bool = False) -> tuple[str, bool]:
    """Run one cell; return (what it printed + any error, job finished?).

    A model's cell may only use robo's public methods: anything reaching for private parts
    (robo._robot, dunders, imports, getattr) is refused before it runs, so the model can't
    get at the motors behind our safety checks."""
    if not trusted and (bad := PRIVATE.search(code)):
        return f"REFUSED: '{bad.group(0)}' is not allowed. Use only robo's methods, math and basic Python.", False
    out = io.StringIO()
    namespace = {"__builtins__": SAFE_BUILTINS, "robo": robo, "math": math}
    finished = False
    with contextlib.redirect_stdout(out):
        try:
            exec(compile(code, "<cell>", "exec"), namespace)
        except JobDone:
            finished = True
        except Exception as error:  # the model sees the error and can fix its code
            line = traceback.extract_tb(error.__traceback__)[-1].lineno
            print(f"ERROR on line {line}: {type(error).__name__}: {error}")
    return out.getvalue().strip() or "(no output)", finished


def extract_code(reply: str) -> str | None:
    match = re.search(r"```(?:python)?\s*\n(.*?)```", reply, re.S)
    return match.group(1) if match else None


# -- the agent page: watch the agent and answer its questions -----------------------
PAGE_PORT = 8811


class AgentPage:
    """http://127.0.0.1:8811/agent shows the agent's steps and newest photo, and is where a
    person answers robo.ask_human (typed, or spoken in Chrome/Edge). A typed answer in the
    terminal also works."""

    def __init__(self, port: int = PAGE_PORT) -> None:
        import queue
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        self.turns: list[dict] = []
        self.state = "starting"
        self.question: str | None = None
        self.answers: "queue.Queue[str]" = queue.Queue()
        self.photo: bytes = b""
        self.photo_n = 0
        self.finished = False
        page = (Path(__file__).parent / "agent.html").read_bytes()
        me = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args) -> None:
                pass

            def _send(self, body: bytes, ctype: str) -> None:
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:
                path = self.path.split("?")[0]
                if path in ("/", "/agent"):
                    self._send(page, "text/html")
                elif path == "/status":
                    self._send(json.dumps({"state": me.state, "turns": me.turns, "question": me.question,
                                           "photo": me.photo_n, "finished": me.finished}).encode(),
                               "application/json")
                elif path == "/photo.jpg":
                    self._send(me.photo, "image/jpeg")
                else:
                    self.send_error(404)

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length) or b"{}") if length else {}
                if self.path.startswith("/answer") and body.get("text"):
                    me.answers.put(str(body["text"]))
                self._send(b"{}", "application/json")

        try:
            server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        except OSError:
            print(f"[agent] port {port} is busy: the agent page is off (answer in the terminal)", flush=True)
            return
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        print(f"[agent] watch and answer at http://127.0.0.1:{port}/agent", flush=True)

    def ask(self, question: str) -> str:
        """Wait for an answer from the page or the terminal, whichever comes first."""
        import sys
        import threading
        self.question = question
        print(f"\n[robot asks] {question}\n(answer on the agent page, or type it here and press Enter)", flush=True)
        if sys.stdin and sys.stdin.isatty():
            threading.Thread(target=lambda: self.answers.put(sys.stdin.readline().strip()), daemon=True).start()
        answer = self.answers.get()
        self.question = None
        return answer


# -- brains ---------------------------------------------------------------------------
REPLY_DEADLINE_S = 150  # the longest one model reply may take, start to finish


def _read_reply(request: urllib.request.Request, deadline_s: float) -> str:
    """Send one chat request and return the reply text, giving up after deadline_s IN TOTAL.

    A plain socket timeout is not enough: while a free model is queued, OpenRouter keeps the
    connection alive by sending blank padding, so no single read ever times out and a call can
    hang for hours. Reading in small pieces lets us check the clock between them."""
    deadline = time.monotonic() + deadline_s
    with urllib.request.urlopen(request, timeout=30) as response:
        chunks = []
        while True:
            if time.monotonic() > deadline:
                raise TimeoutError
            chunk = response.read1(4096)  # returns what has arrived, so the clock is checked often
            if not chunk:
                break
            chunks.append(chunk)
    return json.loads(b"".join(chunks))["choices"][0]["message"]["content"] or ""


class ChatBrain:
    """Any OpenAI-compatible chat endpoint: Gemini, OpenRouter, a local vLLM."""

    def __init__(self) -> None:
        load_environment()
        self.base_url = os.environ.get("AGENT_BASE_URL",
                                       "https://generativelanguage.googleapis.com/v1beta/openai").rstrip("/")
        self.model = os.environ.get("AGENT_MODEL") or os.environ.get("GEMINI_MODEL") or MODEL_DEFAULT
        self.key = os.environ.get("AGENT_API_KEY", os.environ.get("GEMINI_API_KEY", ""))
        self.messages: list[dict] = [{"role": "system", "content": SYSTEM_PROMPT}]

    @staticmethod
    def _image(jpeg: bytes) -> dict:
        return {"type": "image_url",
                "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()}}

    def next_cell(self, text: str, images: list[bytes]) -> str:
        self.messages.append({"role": "user", "content": [{"type": "text", "text": text},
                                                          *(self._image(j) for j in images)]})
        body = json.dumps({"model": self.model, "messages": self.messages, "temperature": 0.2}).encode()
        headers = {"Content-Type": "application/json"}
        if self.key:
            headers["Authorization"] = f"Bearer {self.key}"
        request = urllib.request.Request(f"{self.base_url}/chat/completions", data=body, headers=headers)
        for attempt in (1, 2, 3):
            try:
                reply = _read_reply(request, deadline_s=REPLY_DEADLINE_S)
                break
            except TimeoutError:
                if attempt < 3:
                    print(f"[brain] no reply within {REPLY_DEADLINE_S} s, asking again", flush=True)
                    continue
                raise SystemExit(f"The model gave no reply within {REPLY_DEADLINE_S} s, 3 times. "
                                 "Free models can queue for a long time: try again later or another model.") from None
            except urllib.error.HTTPError as error:
                detail = error.read().decode(errors="replace")[:300]
                if error.code in (429, 500, 502, 503) and attempt < 3:
                    print(f"[brain] busy ({error.code}), retrying in {5 * attempt} s", flush=True)
                    time.sleep(5 * attempt)
                    continue
                hint = " (Gemini: give the key an API restriction in AI Studio)" if error.code == 403 else ""
                raise SystemExit(f"The model's API refused the request: {error.code} {detail}{hint}") from None
        # keep the history small: old photos are dropped, their text stays
        for message in self.messages[1:-1]:
            if isinstance(message["content"], list):
                message["content"] = [p for p in message["content"] if p["type"] == "text"]
        self.messages.append({"role": "assistant", "content": reply})
        return reply


class FakeBrain:
    """A scripted stand-in (simulator only): finds parts by colour and sorts them like a model
    would, retrying a miss. It tests the tools and the loop, not intelligence."""

    model = "fake-brain"

    def __init__(self, task: dict | None, scene: str) -> None:
        self.scene = scene
        self.colour = next(c for c in ("purple", "red", "green") if c in task["object"]) if task else None
        self.step = 0

    def next_cell(self, text: str, images: list[bytes]) -> str:
        self.step += 1
        if self.scene == "sorting":
            return self._sorting_cell(text)
        if self.step == 1:
            return "Look at the table first.\n```python\nprint(robo.look())\n```"
        if "DONE_CHECK" in text:
            return "The part is in the tray.\n```python\nrobo.done('the part is in the tray')\n```"
        return (f"Pick the {self.colour} part and put it in the tray, retrying a miss.\n```python\n"
                f"for attempt in range(3):\n"
                f"    o, t = robo._fake_find('{self.colour}'), robo._fake_find('blue')\n"
                f"    if o is None or t is None:\n        print('cannot see it'); break\n"
                f"    if robo.pick_at(*robo.to_table(*o, height=0.04)):\n"
                f"        robo.place_at(*robo.to_table(*t, height=0))\n"
                f"        robo.look()\n"
                f"        print('DONE_CHECK' if robo._fake_find('{self.colour}') else 'gone?')\n"
                f"        break\n"
                f"    print('missed, looking again'); robo.look()\n"
                f"```")


    def _sorting_cell(self, text: str) -> str:
        if self.step == 1:
            return "Rule from the demonstration: plain parts go on the OK square, red-marked parts in the tray.\n```python\nprint(robo.look())\n```"
        if "ALL_SORTED" in text:
            return "Everything is sorted.\n```python\nrobo.done('all parts sorted')\n```"
        return ("Sort every part; ask about any sticker I have not seen.\n```python\n"
                "parts, ok, tray = robo._fake_parts()\n"
                "for name, xy, mark in parts:\n"
                "    if mark is None:\n        where = ok\n"
                "    elif mark == 'red':\n        where = tray\n"
                "    else:\n"
                "        answer = robo.ask_human(f'This part has a {mark} sticker I have not seen before: '\n"
                "                                'should it go on the OK square or in the reject tray?')\n"
                "        print('person said:', answer)\n"
                "        where = tray if ('tray' in answer.lower() or 'reject' in answer.lower()) else ok\n"
                "    print(name, 'holding' if robo.pick_at(*xy) else 'missed')\n"
                "    robo.place_at(*where)\n"
                "robo.look()\n"
                "print('ALL_SORTED' if not robo._fake_parts()[0] else 'parts left')\n```")


# -- the job ---------------------------------------------------------------------------
def first_message(record: Path, task: dict | None) -> tuple[str, list[bytes]]:
    """The demonstration as the model sees it: every grab-and-drop the person made (misses
    are never recorded), marked G1/D1, G2/D2... on the before photo, plus the after photo."""
    if not (record / "events.json").exists():  # taught by video: the rule, plus a few frames
        frames = [f.read_bytes() for f in sorted(record.glob("frame_*.jpg"))]
        text = (f"A person showed the job in a short video (frames attached: start, middle, end). "
                f"The rule they showed: {task['rule']}\n"
                f"Apply this rule to the table as it is now. Start with robo.look().")
        return text, frames
    events = json.loads((record / "events.json").read_text())["events"]
    marks, pair = [], 0
    for e in events:
        if "pixel_in_before" not in e:
            continue
        pair += e["type"] == "pick"
        marks.append((*e["pixel_in_before"], f"{'G' if e['type'] == 'pick' else 'D'}{pair}"))
    before = _mark((record / "before.jpg").read_bytes(), marks)
    after = (record / "after.jpg").read_bytes()
    text = (f"A person just showed the job by hand, {pair} grab-and-drop move(s). Image 1: the table BEFORE; "
            f"G1 is where they grabbed first and D1 where they put it down, G2/D2 the second move, and so on. "
            f"Image 2: the table AFTER.\n")
    if task:
        text += f"An earlier reading of the demonstration: {task['task']}.\n"
    text += ("Work out the rule behind what they did, say it in one sentence, then apply it to the table "
             "as it is now (it has changed since). Start with robo.look().")
    return text, [before, after]


class _NoPage:
    """Stands in for the agent page when nobody watches (the test bench)."""
    turns: list = []
    state = photo = photo_n = finished = None

    def __setattr__(self, name, value):
        pass


async def run_job(record: Path, camera_name: str = "sim", fake: bool = False,
                  max_turns: int = MAX_TURNS, ask_human=None, page: bool = True) -> dict:
    task_file = record / "task.json"
    task = json.loads(task_file.read_text()) if task_file.exists() else None
    scene = "blocks"
    if fake:
        scene = json.load(urllib.request.urlopen("http://127.0.0.1:8800/state", timeout=5)).get("scene", "blocks")
        if scene == "blocks" and task is None:
            raise SystemExit("--fake-brain needs a task.json: run 'understand --fake-gemini' first.")
    brain = FakeBrain(task, scene) if fake else ChatBrain()
    folder = record / f"agent_{datetime.now().strftime('%H%M%S')}"
    folder.mkdir(parents=True)
    print(f"Agent ({brain.model}) on record {record.name}\nRun saved in {folder}", flush=True)
    transcript: list[dict] = []
    finished = False
    page = AgentPage() if page else _NoPage()
    async with Robot.connect("show me once: agent") as robot:
        camera = OverheadCamera.from_name(camera_name, robot.station)
        robo = Robo(robot, camera, asyncio.get_running_loop(), folder, ask_human or page.ask)
        text, images = first_message(record, task)
        errors: list[str] = []
        started = time.monotonic()
        for turn in range(1, max_turns + 1):
            page.state = f"step {turn}: thinking..."
            reply = await asyncio.to_thread(brain.next_cell, text, images)
            code = extract_code(reply)
            thought = reply.split("```")[0].strip()
            print(f"\n--- turn {turn} --- {thought}", flush=True)
            if code is None:
                text, images = "Reply with exactly one ```python``` block.", []
                transcript.append({"turn": turn, "reply": reply, "output": "(no code)"})
                continue
            print(code.rstrip(), flush=True)
            page.state = f"step {turn}: running the code"
            photos_before = robo.photos_taken
            output, finished = await asyncio.to_thread(run_cell, code, robo, fake)
            if robo.photo:
                page.photo, page.photo_n = robo.photo, robo.photos_taken
            print(f">>> {output}", flush=True)
            transcript.append({"turn": turn, "thought": thought, "code": code, "output": output})
            page.turns.append(transcript[-1])
            (folder / "transcript.json").write_text(json.dumps(transcript, indent=2))
            if finished:
                print(f"\nDone: {robo.summary}")
                page.state, page.finished = f"Done: {robo.summary}", True
                break
            text = f"Output:\n{output}"
            errors.append(output if "ERROR" in output or "REFUSED" in output else "")
            if len(errors) >= STUCK_TURNS and errors[-1] and len(set(errors[-STUCK_TURNS:])) == 1:
                text += ("\nYou have hit the same error " f"{STUCK_TURNS}" " times in a row: you seem stuck. "
                         "Change approach, ask the person with robo.ask_human, or stop with "
                         "robo.done('could not finish: <why>').")
            images = []
            if robo.photos_taken > photos_before:
                text += f"\nNewest photo (photo {robo.photos_taken}) attached."
                images = [robo.photo]
        else:
            print(f"\nStopped after {max_turns} turns without robo.done().")
            page.state, page.finished = f"Stopped after {max_turns} steps", True
        await robot.park()
    (folder / "actions.txt").write_text("\n".join(robo.log) + "\n")
    summary = {"finished": finished, "summary": robo.summary, "turns": len(transcript), "model": brain.model,
               "seconds": round(time.monotonic() - started), **robo.stats}
    (folder / "summary.json").write_text(json.dumps(summary, indent=2))
    return summary
