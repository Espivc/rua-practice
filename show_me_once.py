"""Show me once: show the robot a task with your hand, then Gemini repeats it.

Start the station and a simulator first:  ./start.sh show
Then, in another terminal tab:

  uv run python show_me_once.py calibrate     check the camera sees the mat markers; saves records/calibration.jpg
  uv run python show_me_once.py pick-test     (simulator only) pick each block and drop it in the tray
  uv run python show_me_once.py mirror        open http://127.0.0.1:8810/hand: the arm follows your hand
  uv run python show_me_once.py understand    Gemini reads the latest Show record and names the task
  uv run python show_me_once.py do            Gemini repeats that task from the overhead camera (fixed script)
  uv run python show_me_once.py agent         an AI agent does the job itself by writing Python (see showme/agent.py)

Add --camera table to use a real overhead camera through RUA (start RUA with --camera table=0).
"""

import argparse
import asyncio
import json
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw

from showme.camera import OverheadCamera
from showme.skills import Robot
from showme.table import TableMap, load_table, marker_corners

RECORDS = Path(__file__).resolve().parent / "records"


async def calibrate(camera_name: str) -> None:
    async with Robot.connect("calibrate") as robot:
        await robot.park()
        camera = OverheadCamera.from_name(camera_name, robot.station)
        rgb = await camera.rgb()
    table = load_table()
    tm = TableMap.from_image(rgb, table)
    img = Image.fromarray(rgb)
    draw = ImageDraw.Draw(img)
    box = table["safe_box"]
    corners = [(box["x"][1], box["y"][1]), (box["x"][1], box["y"][0]),
               (box["x"][0], box["y"][0]), (box["x"][0], box["y"][1])]
    draw.polygon([tm.table_to_pixel(x, y) for x, y in corners], outline=(0, 200, 255), width=3)
    for mid in table["markers"]["centres"]:
        draw.polygon([tm.table_to_pixel(x, y) for x, y in marker_corners(table, int(mid))],
                     outline=(255, 255, 0), width=3)
    RECORDS.mkdir(exist_ok=True)
    img.save(RECORDS / "calibration.jpg")
    print("Found the mat markers. Saved records/calibration.jpg: yellow squares should sit on the markers,")
    print("and the blue box is the work zone where the cube and the tray must stay.")


async def pick_test() -> None:
    def scene() -> dict:
        return json.load(urllib.request.urlopen("http://127.0.0.1:8800/state", timeout=5))

    async with Robot.connect("pick test") as robot:
        await robot.park()
        for name in scene()["blocks"]:
            s = scene()
            await robot.pick_at(*s["blocks"][name]["xy"])
            await robot.drop_at(*s["tray"]["xy"])
            print(f"{name:7} in the tray: {'yes' if scene()['blocks'][name]['in_tray'] else 'NO'}")
        await robot.park()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step", choices=["calibrate", "pick-test", "mirror", "understand", "do", "agent"])
    parser.add_argument("--camera", default="sim", help="'sim' (default) or a RUA camera name such as 'table'")
    parser.add_argument("--record", help="Show record folder name in records/ (default: the latest)")
    parser.add_argument("--fake-gemini", action="store_true",
                        help="simulator only: answer from the simulator's own state instead of calling Gemini")
    parser.add_argument("--fake-brain", action="store_true",
                        help="agent step, simulator only: a scripted stand-in instead of an AI model")
    parser.add_argument("--max-turns", type=int, default=20, help="agent step: most code cells the model may write")
    args = parser.parse_args()
    if args.step == "calibrate":
        asyncio.run(calibrate(args.camera))
    elif args.step == "pick-test":
        asyncio.run(pick_test())
    elif args.step == "mirror":
        from showme.mirror import run_mirror
        asyncio.run(run_mirror(args.camera))
    elif args.step == "agent":
        from showme.agent import run_job
        record = args.record or (RECORDS / "latest.txt").read_text().strip()
        asyncio.run(run_job(RECORDS / record, args.camera, fake=args.fake_brain, max_turns=args.max_turns))
    else:
        from showme import gemini
        record = args.record or (RECORDS / "latest.txt").read_text().strip()
        run = gemini.understand if args.step == "understand" else gemini.repeat
        asyncio.run(run(RECORDS / record, args.camera, fake=args.fake_gemini))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("stopped")
