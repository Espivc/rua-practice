<p align="center">
  <img alt="A simulated SO-101 arm carrying a purple block over a tray on the printed A3 mat" src="./media/readme/hero.jpg" width="420px">
</p>

<h1 align="center">Show me once</h1>

<p align="center"><b>Teach a robot arm a task by doing it once with your hand. It understands what you did, and repeats it, even after the scene has changed.</b></p>

<div align="center">

[![Hebbian RUA SDK](https://img.shields.io/badge/Hebbian-RUA%20SDK%200.1.2-6f42c1)](https://github.com/Hebbian-Robotics/rua)
[![Gemini 4](https://img.shields.io/badge/Google-Gemini%204-4285F4?logo=googlegemini&logoColor=white)](https://ai.google.dev)
[![SO-101](https://img.shields.io/badge/arm-SO--101-FFD21E)](https://huggingface.co/docs/lerobot/so101)
[![MuJoCo](https://img.shields.io/badge/sim-MuJoCo%204-1f6feb)](https://mujoco.org)
[![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/downloads/)
[![Platforms](https://img.shields.io/badge/runs%20on-macOS%20%7C%20Linux%20%7C%20Windows%20(WSL2)-555)](#quick-start)

</div>

Built for the **Hebbian × Google DeepMind Robot Use Agent hackathon** (Singapore, 29 Nov 2026).

> **The goal: teach a robot a job in 10 seconds.** A small workshop or warehouse can't afford a robot programmer. A worker shows the arm a job once, by hand, for example sorting good parts from rejects. A Gemini 4 agent then does the job on its own, adapts when things move, and asks *"can you show me?"* when it meets something new. See [Where we're heading](#where-were-heading) for what is built and what is next.

✋ **Show, don't program.** A webcam tracks your hand and the arm mirrors it live. Pinch to grab, pinch again to drop.

🧠 **Understand, not replay.** Gemini 4 looks at the before and after photos and names the task ("put the purple block in the tray"), so the robot learns the *goal*, not a recording of joint angles.

🔎 **Works after things move.** Move the block, move the tray: Gemini finds them again, and a printed ArUco mat turns camera pixels into table positions to the millimetre.

✅ **Checks its own work.** A grip check notices when the jaws closed on nothing, so a missed grab is never learned or counted. After each attempt Gemini looks at the table; if the task isn't done, the arm looks again and retries.

🛡️ **Safe by design.** Every move goes through Hebbian's RUA SDK with reach checks, a fixed work zone and a parked pose that keeps the camera's view clear.

🔊 **Optional voice.** The robot can narrate what it's doing and take "start" / "stop" by voice while your hand is busy.

## Demo

<p align="center">
  <img alt="Full demo in the simulator: show by hand, understand, the block is moved, the arm repeats the task" src="./media/readme/demo.gif" width="800px">
  <br><sub>The whole loop in the simulator (about 3× speed). Left: the overhead camera Gemini sees. Right: side view.</sub>
</p>

## How it works

<p align="center">
  <img alt="Show, understand, find, do and check" src="./media/readme/how_it_works.svg" width="900px">
</p>

1. **Show.** The browser tracks your hand with MediaPipe and streams it to the arm through RUA about 10 times a second. Each pinch is logged with where it happened, and the overhead camera takes a photo before and after.
2. **Understand.** Gemini 4 gets both photos with the grab and drop spots marked, and answers in JSON: the task, the object, the target.
3. **Find.** For every attempt Gemini points at the object and the target in a fresh overhead photo. The four ArUco markers on the mat give a pixel-to-table homography, with a correction for the object's height.
4. **Do and check.** RUA picks with the gripper pointing straight down and places it on the target, then parks. Gemini checks the result; up to 3 attempts.

### Where Gemini 4 and the RUA SDK are used

| Step | Gemini 4 | Hebbian's RUA SDK |
| --- | --- | --- |
| Learn the job from a hand demonstration or a phone video | Gemini 4 Carbon writes the rule | Streams the hand-mirrored moves to the arm |
| Find parts in the overhead photo | Gemini 4 Hydrogen points at them | Reads the overhead camera |
| Do the job | Gemini 4 Hydrogen writes each step as a short Python cell | Every move: reach checks, pose previews, the lease, the gripper |
| Show the plan before moving | Gemini 4 Hydrogen lists every pick and place | |
| Check its own work and ask when unsure | Gemini 4 Hydrogen | Grip check after every close |

If an API key can't use Hydrogen or Carbon, the code falls back to Gemini 4 Argon by itself (`showme/models.py`).

## Quick start

Runs fully in simulation: no arm needed. You need a Mac with Apple silicon, Linux x86-64, or Windows with Ubuntu 24.04 in WSL2 (run the commands in the Ubuntu terminal and open the pages in your Windows browser).

```bash
# 1. Install uv (Python project manager)
curl -LsSf https://astral.sh/uv/install.sh | sh && source $HOME/.local/bin/env

# 2. Get the code
git clone https://github.com/Espivc/rua-practice.git
cd rua-practice
uv sync

# 3. Optional: your Gemini key (free at https://aistudio.google.com)
cp .env.example .env        # then paste the key into .env; it is never uploaded

# 4. Start the RUA station and the simulator
./start.sh show             # wait for READY, then open http://127.0.0.1:8800/live
```

Then, in a second terminal:

| Step | Command | What you should see |
| --- | --- | --- |
| 1. Camera check | `uv run python show_me_once.py calibrate` | `records/calibration.jpg`: yellow squares on the 4 markers, a blue box around the work zone |
| 2. Pick test | `uv run python show_me_once.py pick-test` | The arm puts all 3 blocks in the tray |
| 3. Show | `uv run python show_me_once.py mirror` | Open http://127.0.0.1:8810/hand and show the task with your hand |
| 4. Understand | `uv run python show_me_once.py understand` | `Task: Put the purple block in the blue tray` |
| 5. Repeat | `uv run python show_me_once.py do` | The arm repeats the task; `done: True` |

**Agent:** `uv run python show_me_once.py agent` lets an AI model do the job itself by writing short Python cells against our tested skills (look, pick, place, ask the human, done). Watch it, and answer its questions by typing or speaking, at http://127.0.0.1:8811/agent. Every run is saved in the Show record's folder. Before the arm moves, the agent draws its plan on the photo (green circle: pick, blue square: place) and shows it on that page; any pick or place it didn't show first is refused. Add `--approve-plans` to make it wait for your OK on each plan. Models: fast steps use Gemini 4 Hydrogen and working out the job uses Gemini 4 Carbon, falling back to Gemini 4 Argon if your key can't use them (change them in `.env`, see `.env.example`; OpenRouter or your own server also work); `--fake-brain` runs a scripted stand-in with no model at all.

**The sorting job:** `./start.sh sorting`, then `uv run python show_me_once.py sim-demo` (records a demonstration without a hand and plays judge; add `--odd` for a part the robot has never seen), then `agent`.

**Teach by video instead:** `uv run python show_me_once.py understand --video clip.mp4` lets Gemini watch a short phone clip of the job and write the rule; then run `agent`. Needs a Gemini key.

**Test the vision without the arm:** put the printed mat under a USB webcam with a few objects on it, then run `uv run python show_me_once.py vision-test --camera usb:1` (on a Mac, `usb:0` is usually the built-in camera). Gemini lists every object; you get each one's position on the table, whether the arm can reach and grip it, and a marked photo in `records/vision-<time>/`. Put one object in the middle of the OK square to measure the error in millimetres; add `--runs 3` to see how steady it is. Needs a Gemini key. No A3 printer? Print `mat_A4_practice.pdf` on A4 at 100% and add `--practice-mat`: same markers and an OK square, for camera tests only (the arm needs the A3 mat).

**Make the 1-minute demo video:** drop your clips into `film/` with the names in `video_shots.json` (`1_show.mp4`, `3_plan.jpg`, ...), add `film/voiceover.m4a` if you have one, then run `uv run python show_me_once.py make-video`. It builds `records/demo.mp4` (60 s, 1080p, captions and title cards) in under a minute; a missing clip becomes a placeholder. `record-sim --out film/4_do.mp4 --seconds 30` records simulator footage; then set `corner_note` to `"Simulator"` in `video_shots.json` so the video says so.

No Gemini key yet? Add `--fake-gemini` to steps 4 and 5: a colour detector stands in so you can test everything else. Only one command can drive the arm at a time, so stop the previous one with Ctrl+C.

<details>
<summary><b>Showing a task with your hand (mirror mode)</b></summary>

1. Open http://127.0.0.1:8810/hand in Chrome or Edge and allow the camera.
2. Press **Start show** (or tick **Voice** and say "start"). The arm parks and the "before" photo is taken.
3. Hold one hand up to the webcam. The gripper follows it: left and right are left and right; raising your hand moves the gripper away from the base.
4. Hold the gripper over a block and **pinch** your thumb and index finger to grab it. Move to the tray and pinch again to drop it. A pinch over empty table just reopens the gripper ("missed"); it is not recorded, so try again as often as you like. The robot learns from your last grab and drop.
5. Press **Stop show** (or say "stop"). The "after" photo and the Show record are saved in `records/`.

</details>

<details>
<summary><b>Playing the judge: change the scene before step 5</b></summary>

```bash
curl -X POST 127.0.0.1:8800/reset                                         # everything back to the start
curl -X POST 127.0.0.1:8800/move -d '{"name":"purple","x":0.15,"y":0.06}'  # move a block
curl -X POST 127.0.0.1:8800/move -d '{"name":"tray","x":0.17,"y":-0.06}'   # move the tray
```

Keep blocks and the tray inside the work zone: x 0.13 to 0.23 m, y −0.13 to 0.13 m.

</details>

## Hardware for the real arm

| Part | Notes |
| --- | --- |
| [SO-101](https://huggingface.co/docs/lerobot/so101) follower arm | Provided at the hackathon, one per team. Driven through Hebbian's RUA station. |
| 1080p USB webcam on a clamp or boom arm | About 62 cm above the mat, looking straight down, with the arm at the bottom of the image. |
| Laptop webcam | For hand tracking in mirror mode. |
| Printed A3 mat | `mat_A3.pdf`, black and white, at 100% scale. |
| Parts, 4 cm cubes | Light and easy to grip. The OK area holds 4 side by side. |
| Low tray, about 11 cm square | Walls under 3 cm: the arm hovers at most about 6 cm above the table. |
| Optional: small USB or Bluetooth speaker | For the voice add-on in a noisy hall. |

## The printed mat

<p align="center">
  <img alt="The A3 mat: four ArUco markers, the work zone and the arm's base outline" src="./media/readme/mat.png" width="560px">
</p>

`mat_A3.pdf` is the real-world twin of the simulator's mat: the simulator textures its table with the very same image. Print it in black and white on A3 at 100% (the bar must measure 10 cm), tape it flat and stand the arm's base on the dashed outline. The work zone and the four markers are then exactly where `table.json` says, so nothing needs measuring. The camera needs only 2 of the 4 markers, so the arm may hide some. Regenerate the mat with `uv run python print_mat.py` if `table.json` changes.

**On the real arm, in this order:** start the station with `./start.sh real 1` (the arm plugged in by USB, camera 1 as the overhead camera), then `calibrate --camera table` (camera sees the 4 markers), `grip-check --camera table` (measures how far the gripper closes empty and on a part, and saves the threshold that spots missed grabs), and `calibrate-arm --camera table` (below). If the camera won't work through the station, start it as `./start.sh real` and use `--camera usb:1` instead.

**Before the first real run, let the arm calibrate itself** (about 3 minutes): `uv run python show_me_once.py calibrate-arm --camera table`. Clear the work zone, put one part on the OK square when asked, and the arm picks and places it a few times while the overhead camera measures how far its base is off the printed outline. It shows the result and saves it to `table.json` (`arm_offset`) only if you confirm. Practise it in the simulator with a deliberately misplaced arm: `./start.sh sorting --arm-misplaced 0.008,-0.006`, then `uv run python show_me_once.py calibrate-arm`.

If your camera height differs from 62 cm, put it in `table.json` (`camera_height`).

<details>
<summary><b>Project layout</b></summary>

```
show_me_once.py      The command line: calibrate, pick-test, mirror, understand, do
showme/
  skills.py          park, hover, pick_at, drop_at on top of Hebbian's RUA SDK, with reach checks
  mirror.py          Mirror mode: hand → arm streaming, pinch to grab/drop, the Show record
  hand.html          Browser page: MediaPipe hand tracking, overhead view, optional voice
  gemini.py          Gemini 4: understand the Show record, point at objects, check the result
  table.py           ArUco markers → pixel-to-table homography, with height correction
  camera.py          Overhead camera: the simulator, or a real camera through RUA
show_sim.py          MuJoCo simulator: arm, mat, blocks, tray, cameras, scene API on :8800
table.json           Table layout: the one source for the simulator, the code and the mat
print_mat.py         Makes mat_A3.pdf from table.json
start.sh             Starts the RUA station and a simulator
sim.py, press_test.py  An earlier practice task: pressing buttons on a pump panel
```

</details>

## Limitations

- **Small reach pointing down.** The SO-101 can only hover about 6 cm above the table, between 13 and 23 cm in front of its base. That sets the work zone and the tray height.
- **Simplified grasping in the simulator.** A block sticks to the jaws when they close around it. Real foam cubes can slip, so the real arm still needs grip tuning.
- **2D understanding.** Gemini reasons from a top-down photo; heights come from `table.json`, not from depth sensing.
- **One object per task** for now: pick one thing, place it in one target.

## Where we're heading

**Built and tested in the simulator:** hand-mirroring with pinch to grab, the grip check, the Show record, Gemini understanding the task, and a scripted repeat that works after the block and the tray are moved (tested with a stand-in for Gemini).

**Next: an agent in the loop.** Today a fixed script runs the repeat (pick, place, check, retry) and Gemini only names and points. Next, Gemini 4 drives the job itself through RUA's agent loop, step by step, with tools we write and test:

| Tool | What it does |
| --- | --- |
| `look` | Takes an overhead photo; pixels map to table positions through the mat's markers |
| `pick_at(x, y)` | Picks up what is there; reports "missed" if the gripper closed on nothing |
| `place_at(x, y)` | Puts down what is held |
| `ask_human(question)` | Asks the person, or asks them to show it by hand |
| `done` | Ends the job when the photo shows it is finished |

Every tool checks the arm's reach before it moves. The scripted repeat stays as a switch for the stage.

**The demo job: sorting parts.** Show one good part onto a printed OK square and one marked part into a reject tray. The agent states the rule it learned and sorts the rest. When a judge adds a part it has never seen, it asks to be shown.

**Next:** per-object sizes, so bottles and soft toys each get the right grip; practising the job in the simulator twin before the real arm moves.

## Troubleshooting

- **Gemini returns 403:** Google rejects API keys with no restriction. In AI Studio, add an API restriction to the key (Generative Language API).
- **"Only one program can move the arm at a time":** stop the other command with Ctrl+C, wait a few seconds, try again.
- **Something stuck:** run `./start.sh show` again; it restarts the station and the simulator.
- **Found a problem or have an idea?** Open an [issue](https://github.com/Espivc/rua-practice/issues/new/choose) and pick **Something went wrong** or **Idea or feedback**: the form asks for everything needed. Never paste keys or passwords.

## Acknowledgements

- [Hebbian Robotics](https://github.com/Hebbian-Robotics/rua) for the RUA SDK, and Google DeepMind for Gemini.
- [LeRobot](https://huggingface.co/docs/lerobot/so101) for the SO-101 arm.
- [PyRUA-Lean](https://github.com/DAGroup-PKU/PyRUA-Lean) (DAGroup-PKU, Apache-2.0) for the agent design: the model writes Python cells against a robot library instead of one tool call per move.
- [goof-e](https://github.com/pjoshi30/goof-e), an open-source SO-101 desk robot, for the idea of a printed ArUco mat and practical lessons on real-arm calibration and gripping.
- [MediaPipe](https://ai.google.dev/edge/mediapipe) for hand tracking, and [MuJoCo](https://mujoco.org) for simulation.
