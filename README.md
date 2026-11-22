# RUA practice: "Show me once"

Practice code for the Hebbian x Google DeepMind RUA hackathon (29 Nov 2026). You show an SO-101 arm a task with your hand (it copies you live), then Gemini repeats the task on its own, even after the objects are moved. Everything runs in a MuJoCo simulator today; the same code is meant for the real arm on the day.

## 1. Set up (once, about 15 minutes)

You need a Mac with Apple silicon (macOS 14+), Linux x86-64, or Windows with **Ubuntu 24.04 in WSL2**. On Windows, run every command below inside the Ubuntu terminal, and open the web pages in your normal Windows browser.

1. Install uv (Python project manager):
   ```
   curl -LsSf https://astral.sh/uv/install.sh | sh
   source $HOME/.local/bin/env
   ```
2. Get the code. The repo is private: accept the GitHub invite first, then:
   ```
   git clone https://github.com/Espivc/rua-practice.git
   cd rua-practice
   git checkout show-me-once
   uv sync
   ```
   If `git clone` asks for a password, run `gh auth login` first, or clone with the GitHub Desktop app.
3. Gemini key (only for steps 4 and 5 below): make a free key at [Google AI Studio](https://aistudio.google.com), then:
   ```
   cp .env.example .env
   ```
   and replace `paste-your-key-here` in `.env` with your key. `.env` is never uploaded to GitHub.

## 2. Start the simulator

```
./start.sh show
```

Wait for `READY`, then open http://127.0.0.1:8800/live: the overhead camera (left) and a front view (right). Run `./start.sh show` again whenever something gets stuck.

## 3. Try each step

Run these in a **second** terminal tab, inside the `rua-practice` folder. Only one of them can move the arm at a time: stop the previous one with Ctrl+C before starting the next.

| Step | Command | What you should see |
| --- | --- | --- |
| 1. Camera check | `uv run python show_me_once.py calibrate` | `records/calibration.jpg`: yellow squares on the 4 black-and-white markers, a blue box around the work zone |
| 2. Pick test | `uv run python show_me_once.py pick-test` | The arm puts all 3 blocks in the tray; 3 lines ending in `yes` |
| 3. Show (mirror) | `uv run python show_me_once.py mirror` | See "Mirror mode" below |
| 4. Understand | `uv run python show_me_once.py understand` | One line like `Task: Put the purple block in the blue tray` |
| 5. Repeat | `uv run python show_me_once.py do` | The arm repeats the task; `done: True` |

Before step 2 or 5, reset the scene with `curl -X POST 127.0.0.1:8800/reset`. To play judge before step 5, move a block somewhere new: `curl -X POST 127.0.0.1:8800/move -d '{"name":"purple","x":0.20,"y":0.0}'`. Blocks and the tray must stay inside the blue box (x 0.13 to 0.23, y -0.13 to 0.13).

**No Gemini key yet?** Add `--fake-gemini` to steps 4 and 5. A colour detector stands in for Gemini, so you can test everything else.

### Mirror mode

1. Open http://127.0.0.1:8810/hand and allow the camera. The hand model loads from Google's servers, so you need internet.
2. Press **Start show**. The arm parks and takes a "before" photo.
3. Hold one hand up in front of your laptop camera. The gripper follows it above the table: right and left on screen are right and left in the overhead view; up is away from the arm.
4. Hold the gripper over a block and **pinch** thumb and index finger: the arm grabs it. Move to the tray and pinch again: it drops it.
5. Press **Stop show**. The arm parks, takes an "after" photo, and saves the Show record in `records/`.
6. Press Ctrl+C in the mirror tab, then run steps 4 and 5.

## 4. Tell us how it went

Open an issue at https://github.com/Espivc/rua-practice/issues with:
- your computer (Mac / Windows + WSL / Linux),
- which step, what you expected and what happened,
- a screenshot, and the last lines of `logs/sim.log` and `logs/station.log` if something failed.

Ideas and "this felt awkward" notes are just as useful as bugs.

## Good to know

- **The arm's reach is small when pointing straight down:** it can only hover about 6 cm above the table, between 13 and 23 cm in front of its base. That is why the work area is small. It is the real SO-101's geometry, not a simulator limit.
- **Grasping in the simulator is simplified:** a block sticks to the jaws when they close around it and drops when they open. RUA, the arm's motion, the cameras and Gemini are real.
- **The earlier pump-panel practice is still here:** `./start.sh` (no `show`) and `uv run python press_test.py`.
- **The printed mat:** `mat_A3.pdf` is the real-world version of the simulator's mat. Print it in black and white on A3 matte paper at 100% / actual size (check the 10 cm bar), tape it flat, and stand the arm's base on the printed outline. The 4 ArUco markers (black-and-white squares the camera finds by ID; it needs only 2, so the arm may hide some), the work zone and the base are then exactly where `table.json` says, so nothing needs measuring. Regenerate it with `uv run python print_mat.py` if `table.json` changes.
- **Voice (optional add-on, off by default):** tick "Voice" on the hand page. The robot then talks through the computer's speaker ("Got it", "Dropped it") and you can say "start" or "stop" instead of clicking, handy while your hand is busy showing. Voice commands need Chrome or Edge; in a noisy hall keep using the buttons. Untick it and nothing else changes.
- **Gemini key returns 403:** Google rejects keys with no restriction. In AI Studio, set an API restriction on the key (Generative Language API). Tip from the goof-e SO-101 project.
- **Real arm (later):** mount the overhead camera about 62 cm above the mat, looking straight down, with the arm at the bottom of the image. Start RUA with the camera (`--camera table=0`), add `--camera table` to the commands above, and run `calibrate` first. If the camera height differs, put the measured height in `table.json` (`camera_height`).

## What is where

| File | What it does |
| --- | --- |
| `show_sim.py` | The simulator: arm, mat, blocks, tray, cameras; serves the live view and scene state on port 8800 |
| `show_me_once.py` | The commands in the table above |
| `showme/table.py` | Finds the 4 ArUco markers in the overhead photo and turns pixels into table positions |
| `showme/skills.py` | `park`, `hover`, `pick_at`, `drop_at` on top of Hebbian's RUA SDK |
| `showme/mirror.py`, `showme/hand.html` | Mirror mode: hand tracking in the browser, streaming to the arm, the Show record |
| `showme/gemini.py` | Gemini: understand the Show record, point at objects, check the result |
| `table.json` | Table layout and heights: the one source for the simulator, the code and the printed mat |
| `print_mat.py`, `mat_A3.pdf` | The printable A3 mat with the 4 markers, the work zone and the arm's base outline |
| `sim.py`, `press_test.py` | The earlier pump-panel practice |
