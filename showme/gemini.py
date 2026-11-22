"""Gemini's part of Show me once.

understand: from the Show record (before photo with the pick and drop spots marked,
            and the after photo), Gemini writes the task as one sentence, plus what to
            pick and where it goes. Saved as task.json in the record folder.
repeat:     Gemini looks at a fresh overhead photo, points at the object and the target;
            our code turns the points into table positions and RUA picks and drops.
            Gemini then checks the result in a new photo, and we retry up to 3 times.

Set GEMINI_API_KEY in a .env file in this folder (it is never committed). Which Gemini 4 model
does which step is set in showme/models.py: fast steps use gemini-4-hydrogen, working out the
job uses gemini-4-carbon, both overridable in .env. --fake-gemini answers from colours in the
image instead (simulator only), so the whole loop can be tested without a key.
"""

import io
import json
import os
import time
from pathlib import Path

import numpy as np
from hebbian_rua.client.environment import load_environment
from PIL import Image, ImageDraw, ImageFont

from showme import models
from showme.camera import OverheadCamera
from showme.refine import refine
from showme.skills import Robot, SkillError
from showme.table import TableMap, in_safe_box

ATTEMPTS = 3


# -- talking to Gemini ------------------------------------------------------------
def _client():
    from google import genai

    load_environment()
    if not os.environ.get("GEMINI_API_KEY"):
        raise SystemExit("No GEMINI_API_KEY. Put GEMINI_API_KEY=... in a .env file in the rua-practice folder.")
    return genai.Client()


def _json_config():
    from google.genai import types
    return types.GenerateContentConfig(response_mime_type="application/json", temperature=0.0)


def _skip_model(error, model: str, tried: list[str]) -> bool:
    """After an API error: True to try the next model (the key can't use this one)."""
    if not models.is_model_unavailable(error.code, str(error.message)):
        return False
    if model != tried[-1]:
        models.mark_unavailable(model, str(error.message))
        return True
    raise SystemExit(f"Gemini refused {model}: {error.message}\nTurn on billing for the key in AI Studio, "
                     "or use the event's credits.") from None


def _call(role: str, generate, what: str):
    """Run generate(model) with the role's model; if the key can't use that model, fall back
    (showme/models.py). Any other error is raised as it is."""
    from google.genai import errors

    tried = models.candidates(role)
    for model in tried:
        started = time.monotonic()
        try:
            response = generate(model)
        except errors.APIError as error:
            if _skip_model(error, model, tried):
                continue
            raise
        print(f"[gemini] {model} {what} in {time.monotonic() - started:.1f}s", flush=True)
        return response
    raise SystemExit("No Gemini model available to this key.")


async def ask(prompt: str, images: list[bytes], role: str = models.FAST) -> dict:
    """One Gemini call with images; the answer must be JSON. role: models.FAST or models.DEEP."""
    from google.genai import errors, types

    client = _client()
    parts = [types.Part.from_bytes(data=jpeg, mime_type="image/jpeg") for jpeg in images]
    tried = models.candidates(role)
    for model in tried:
        started = time.monotonic()
        try:
            response = await client.aio.models.generate_content(
                model=model, contents=[*parts, prompt], config=_json_config())
        except errors.APIError as error:
            if _skip_model(error, model, tried):
                continue
            raise
        print(f"[gemini] {model} answered in {time.monotonic() - started:.1f}s", flush=True)
        return json.loads(response.text)
    raise SystemExit("No Gemini model available to this key.")


UNDERSTAND_PROMPT = """You are watching a person teach a robot arm by demonstration.
Image 1 is an overhead photo of the table BEFORE. Circle 1 marks where the robot's gripper
grabbed something; circle 2 marks where it let go. Image 2 is the same table AFTER.
Work out the task so it can be repeated even if objects are moved around later.{said}
Answer only JSON:
{{"task": "<one short instruction, like 'Put the purple block in the blue tray'>",
 "object": "<short visual description of the object that was moved>",
 "target": "<short visual description of where it was put (an object or a place)>"}}"""

POINT_PROMPT = """Overhead photo of a robot work table. Ignore the robot arm, the printed paper mat
and its black square markers, lines and text. Find:
- object: {object}
- target: {target}
Point at the centre of the TOP of the object, and at the centre of the target.
Points are [y, x], each from 0 to 1000 across the image (0,0 is the top-left).
If one is not visible, use null. Answer only JSON: {{"object": [y, x] or null, "target": [y, x] or null}}"""

CHECK_PROMPT = """Overhead photo of a robot work table. The task was: {task}
Is it done now? Answer only JSON: {{"done": true or false, "why": "<a few words>"}}"""


# -- fake Gemini for the simulator: colour blobs instead of a model ----------------
# Hue ranges on PIL's 0-255 HSV scale. Hue (not raw RGB) keeps purple apart from the
# blue tray walls, which RGB thresholds mixed up.
COLOURS = {
    "red": [(0, 12), (245, 256)],
    "green": [(70, 110)],
    "blue": [(140, 172)],
    "purple": [(180, 203)],
}


def _mask(rgb: np.ndarray, colour: str) -> np.ndarray:
    hsv = np.array(Image.fromarray(rgb.astype(np.uint8)).convert("HSV")).astype(int)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    hue = np.zeros(h.shape, bool)
    for lo, hi in COLOURS[colour]:
        hue |= (h >= lo) & (h < hi)
    return hue & (s > 100) & (v > 60)


def _blob(rgb: np.ndarray, colour: str) -> tuple[float, float] | None:
    """Centre of the main patch of this colour: median, then mean of pixels near it,
    so a few stray pixels elsewhere in the photo don't drag the point off the object."""
    ys, xs = np.nonzero(_mask(rgb, colour))
    if len(xs) < 30:
        return None
    my, mx = np.median(ys), np.median(xs)
    near = np.hypot(ys - my, xs - mx) < 40
    return float(ys[near].mean()), float(xs[near].mean())


def _colour_word(text: str) -> str:
    for word in COLOURS:
        if word in text.lower():
            return word
    raise ValueError(f"fake Gemini only knows colours {list(COLOURS)}; got '{text}'")


def last_demo(events: list[dict]) -> list[dict]:
    """The demonstration to learn from: the last grab and the drop after it.

    People retry while showing; the last complete grab-and-drop is the one they meant.
    (Missed grabs are never recorded: see the grip check in skills.pick_at.)"""
    picks = [i for i, e in enumerate(events) if e["type"] == "pick"]
    if not picks:
        raise SystemExit("The Show record has no grab in it. Run mirror again and grab something.")
    i = picks[-1]
    drops = [e for e in events[i + 1:] if e["type"] == "drop"]
    return [events[i], *drops[:1]]


def fake_understand(before: bytes, events: list[dict]) -> dict:
    rgb = np.array(Image.open(io.BytesIO(before)).convert("RGB"))
    u, v = events[0]["pixel_in_before"]
    patch = rgb[max(0, v - 25):v + 25, max(0, u - 25):u + 25]
    counts = {c: int(_mask(patch, c).sum()) for c in ("red", "green", "purple")}
    colour = max(counts, key=counts.get)
    return {"task": f"Put the {colour} block in the blue tray", "object": f"the {colour} block",
            "target": "the blue tray"}


def fake_point(rgb: np.ndarray, task: dict) -> dict:
    h, w = rgb.shape[:2]

    def norm(p):
        return None if p is None else [p[0] / h * 1000, p[1] / w * 1000]

    return {"object": norm(_blob(rgb, _colour_word(task["object"]))),
            "target": norm(_blob(rgb, _colour_word(task["target"])))}


def fake_check(rgb: np.ndarray, task: dict) -> dict:
    obj = _blob(rgb, _colour_word(task["object"]))
    ys, xs = np.nonzero(_mask(rgb, _colour_word(task["target"])))
    done = (obj is not None and len(xs) > 30
            and ys.min() < obj[0] < ys.max() and xs.min() < obj[1] < xs.max())
    return {"done": bool(done), "why": "object is inside the target" if done else "object is not in the target"}


# -- drawing marks on photos (for Gemini, and for the team to see what happened) ---
def _mark(jpeg: bytes, points: list[tuple[float, float, str]]) -> bytes:
    img = Image.open(io.BytesIO(jpeg)).convert("RGB")
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=22)
    for u, v, label in points:
        draw.ellipse([u - 16, v - 16, u + 16, v + 16], outline=(255, 140, 0), width=4)
        draw.text((u + 20, v - 14), label, fill=(255, 140, 0), font=font, stroke_width=2, stroke_fill=(0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90)
    return buf.getvalue()


# -- the two steps -------------------------------------------------------------------
async def understand(record: Path, camera_name: str = "sim", fake: bool = False) -> dict:
    before, after = (record / "before.jpg").read_bytes(), (record / "after.jpg").read_bytes()
    record_data = json.loads((record / "events.json").read_text())
    events = last_demo(record_data["events"])
    said = record_data.get("said", "")
    marks = [(*e["pixel_in_before"], str(i + 1)) for i, e in enumerate(events) if "pixel_in_before" in e]
    marked = _mark(before, marks)
    (record / "before_marked.jpg").write_bytes(marked)
    explained = (f'\nWhile showing, the person explained out loud: "{said}". Their words are the strongest '
                 "clue to the rule: use them.") if said else ""
    task = fake_understand(before, events) if fake else await ask(UNDERSTAND_PROMPT.format(said=explained),
                                                                 [marked, after], models.DEEP)
    if said:
        task["said"] = said
    (record / "task.json").write_text(json.dumps(task, indent=2))
    print(f"Task: {task['task']}\n  pick:  {task['object']}\n  place: {task['target']}"
          + (f"\n  heard: {said}" if said else ""))
    return task


async def repeat(record: Path, camera_name: str = "sim", fake: bool = False) -> bool:
    task = json.loads((record / "task.json").read_text())
    print(f"Repeating: {task['task']}")
    async with Robot.connect("show me once: repeat") as robot:
        camera = OverheadCamera.from_name(camera_name, robot.station)
        for attempt in range(1, ATTEMPTS + 1):
            await robot.park()
            jpeg = await camera.jpeg()
            rgb = np.array(Image.open(io.BytesIO(jpeg)).convert("RGB"))
            tm = TableMap.from_image(rgb, robot.table)
            points = fake_point(rgb, task) if fake else await ask(POINT_PROMPT.format(**task), [jpeg])
            if not points.get("object") or not points.get("target"):
                print(f"attempt {attempt}: Gemini can't see {'the object' if not points.get('object') else 'the target'}")
                continue
            ox, oy = tm.point_to_table(points["object"], robot.table["block_height"])
            ox, oy, _ = refine(rgb, tm, ox, oy, robot.table["block_height"])
            tx, ty = tm.point_to_table(points["target"], 0.0)
            h, w = rgb.shape[:2]
            (record / f"repeat_{attempt}.jpg").write_bytes(_mark(jpeg, [
                (points["object"][1] / 1000 * w, points["object"][0] / 1000 * h, "pick"),
                (points["target"][1] / 1000 * w, points["target"][0] / 1000 * h, "place")]))
            print(f"attempt {attempt}: pick at ({ox:.3f}, {oy:.3f}), place at ({tx:.3f}, {ty:.3f})")
            if not (in_safe_box(ox, oy, robot.table) and in_safe_box(tx, ty, robot.table)):
                print("  outside the safe box: move the object or the target back onto the work area")
                return False
            try:
                await robot.pick_at(ox, oy)
                await robot.drop_at(tx, ty)
            except SkillError as error:
                print(f"  move failed: {error}")
                continue
            await robot.park()
            check_jpeg = await camera.jpeg()
            check_rgb = np.array(Image.open(io.BytesIO(check_jpeg)).convert("RGB"))
            verdict = fake_check(check_rgb, task) if fake else await ask(CHECK_PROMPT.format(**task), [check_jpeg])
            (record / f"result_{attempt}.jpg").write_bytes(check_jpeg)
            print(f"  done: {verdict.get('done')} ({verdict.get('why', '')})")
            if verdict.get("done"):
                return True
    print("Gave up after 3 attempts")
    return False


# -- teaching by video ------------------------------------------------------------------
VIDEO_PROMPT = """This short video shows a person doing a job at a robot work table with their
own hands, for example sorting parts. Work out the RULE behind what they did, so that a robot
can apply it to new parts later, even when things are in different places.
Listen too: if the person explains out loud while they work ("red stickers are rejects"), their
words are the strongest clue to the rule. Use them, and say what you heard.
Answer only JSON:
{"task": "<one short instruction>",
 "rule": "<the rule in one or two sentences: which objects go where, and how to tell them apart>",
 "heard": "<what the person said that matters, or empty if they said nothing>",
 "object": "<what gets moved>", "target": "<where things go>"}"""


def understand_video(video: Path, records: Path) -> Path:
    """Gemini watches a phone clip of the job and writes the rule. Makes a new record folder
    the agent can use (task.json with the rule, plus three frames from the clip)."""
    import cv2
    client = _client()
    print(f"Uploading {video.name} to Gemini...", flush=True)
    uploaded = client.files.upload(file=str(video))
    while uploaded.state and uploaded.state.name == "PROCESSING":
        time.sleep(2)
        uploaded = client.files.get(name=uploaded.name)
    if uploaded.state and uploaded.state.name == "FAILED":
        raise SystemExit("Gemini could not process the video. Try a shorter clip (under a minute), MP4.")
    response = _call(models.DEEP, lambda model: client.models.generate_content(
        model=model, contents=[uploaded, VIDEO_PROMPT], config=_json_config()), "watched the video")
    task = json.loads(response.text)
    folder = records / f"video-{time.strftime('%H%M%S')}"
    folder.mkdir(parents=True)
    task["source_video"] = video.name
    (folder / "task.json").write_text(json.dumps(task, indent=2))
    clip = cv2.VideoCapture(str(video))
    frames = int(clip.get(cv2.CAP_PROP_FRAME_COUNT)) or 1
    for i, at in enumerate((0.05, 0.5, 0.95), start=1):  # start, middle, end, for the agent to see
        clip.set(cv2.CAP_PROP_POS_FRAMES, int(frames * at))
        ok, frame = clip.read()
        if ok:
            cv2.imwrite(str(folder / f"frame_{i}.jpg"), cv2.resize(frame, (640, int(640 * frame.shape[0] / frame.shape[1]))))
    clip.release()
    (records / "latest.txt").write_text(folder.name)
    heard = f"\nHeard: {task['heard']}" if task.get("heard") else ""
    print(f"Task: {task['task']}\nRule: {task['rule']}{heard}\nSaved as records/{folder.name}; now run the agent.")
    return folder

