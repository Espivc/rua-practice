# Hardware: what to bring and what to print

The organisers provide the SO-101 arm only. Everything else on this page we bring.

## Buy (3 items, about S$51 estimated)

| Item | Qty | Spec | Notes |
| --- | --- | --- | --- |
| Overhead boom stand | 1 | Desk clamp onto the table edge (opens 5 cm or more), pole 70 cm or more above the table, boom reaching 35–45 cm out, **comes with its own ball head and 1/4"-20 screw** | With a ball head, nothing else is needed to point the camera straight down. Rigid beats tall: a gooseneck wobbles. |
| Small G-clamps | 2 | Opening 5 cm or more | Hold the arm's base on its printed outline, in case none are provided. |
| USB extension cable | 1 | USB 2.0, A-male to A-female, 1.5–2 m | Only if the camera's cable doesn't reach the laptop once the stand is set up. Try first. |

## 3D print (7 parts, no stickers)

STL files are in [`cad/stl/`](../cad/stl). They are made from the sizes in `table.json` by [`cad/make_stl.py`](../cad/make_stl.py), and the simulator draws the parts from the same numbers (`parts` in `table.json`), so the simulator, the README pictures and the printed parts look alike.

| Part | Qty | File | Colour |
| --- | --- | --- | --- |
| Plain part | 3 (2 + 1 spare) | `part_cube_40mm.stl` | Green |
| Reject part | 2 | `part_cube_marked_40mm.stl` | Green, then **red** from 40.0 mm |
| Odd part (never seen before) | 1 | `part_cube_marked_40mm.stl` | Green, then **blue** from 40.0 mm |
| Reject tray | 1 | `reject_tray_110mm.stl` | Blue |

That's 4 print jobs: the 3 plain cubes; the 2 rejects (colour change to red); the odd part (colour change to blue); the tray. One file can be printed several times: the slicer places the copies.

**The colour marks.** The marked cube has a 20 mm square raised 1 mm on top. In the slicer, add a filament (colour) change at 40.0 mm on the layer slider (Bambu Studio, PrusaSlicer and Cura all have it): the cube prints green and the square prints in the new colour.

**Why green.** The code finds each part's exact centre by its colour on the grey mat (`showme/refine.py`), so parts must be a strong colour, not white, grey or black. SO-101 arms are often printed yellow or orange, and a part must not look like the arm. Green also stands apart from the red and blue marks and the blue tray. If the real arm turns out not to be yellow and you only have yellow filament, yellow works: change `colour_rgb` in `table.json` so the simulator matches.

**Print settings.** PLA, 15% infill for the cubes, flat side down, no supports. The tray fits a 220 mm bed. Print one cube first and check it with the vision test before printing the rest:

```bash
uv run python show_me_once.py vision-test --camera usb:1
```

`camera_bracket_L.stl` is a spare, for a stand that has no ball head (it needs two 1/4"-20 screws).

## The layout, and why 40 mm

![Every part to scale on the A3 mat, as the demo ends](layout_to_scale.png)

*To scale, as the demo ends. Made by [`make_layout.py`](make_layout.py) from `table.json`.*

**Three areas in a row:** NEW PARTS on the left (dashed on the mat), OK in the middle, the reject tray on the right. Each holds 2 parts side by side; the tray holds up to 4. The robot only picks from NEW PARTS; it only puts parts down in OK and the tray.

**Why the robot needs room when it picks.** The jaws close sideways, along the row. The simulator measures the real gripper's shape against every part and the tray walls (`show_sim.py`, "jaw clearance"; the test bench fails any run where the gripper would touch something). With the jaws 45% open, the gripper takes about **5 cm toward the tray side and 4 cm the other way** from a part's centre, but only 8 mm along the arm's reach (the orange box above). That's why new parts get their own area, away from everything else. Putting a part down is different: it's released from above, so the gripper never comes below part height, and the OK area and the tray can be tight.

**Why 40 mm:**
- **The mat.** The arm reaches only 13–23 cm in front of its base, a 10 × 26 cm work zone on the A3 mat (420 × 297 mm). Three areas of two 40 mm parts, plus the gripper's room in NEW PARTS, fill it. Bigger parts wouldn't leave that room.
- **The arm's height.** Pointing straight down, the SO-101 hovers at most about 60 mm above the table and holds a part by its middle, so a carried part's bottom is 40 mm up: 15 mm above the tray's 25 mm wall.
- **The gripper.** 45% open (`grasp_opening` 0.45) clears a 40 mm part by about 7 mm on the way down; 35% is too small. That's measured in the simulator; on the real arm, watch the first pick, and the grip check confirms the grip.
- **The camera.** At 62 cm a 1080p webcam sees about 2 pixels per millimetre, so a part is about 90 pixels across and its mark about 45: easy for Gemini to see.

A part may overhang an area's line a little: the lines show where part centres go.

## What the camera sees

![The overhead camera's view in the simulator before the job](../media/readme/overhead.jpg)

*Simulator: the overhead camera before the job, the arm parked at the bottom. A real photo replaces this once the parts are printed.*

## Print on paper

| Item | Qty | Notes |
| --- | --- | --- |
| A3 mat (`mat_A3.pdf`) | 3 | Black and white, 100% scale ("Actual size", not "Fit to page"), matte paper. No lamination: glare hides the markers. After printing, check a marker measures 40 mm. |
| A4 practice mat (`mat_A4_practice.pdf`) | 2 | For camera tests at home only; the arm needs the A3 mat. |

## Already have

- Laptop (a Mac is best: WSL on Windows can't see USB webcams), its charger, a power strip.
- Overhead USB webcam, 1080p, with a tripod thread.
- USB-C hub with two free USB-A ports (arm and camera).
- Masking tape, an LED desk lamp, a phone (for teaching by video), a phone hotspot (every Gemini step needs internet).
- PLA filament in green, red and blue (the tray is blue).
- Photo ID: the event page says a valid ID may be required for check-in (18+).
- A Gemini API key, saved with `./setup.sh`, and the code set up at home (setup downloads a lot).

## Setting up the table

| What | Set it to |
| --- | --- |
| Camera height | 62 cm from the lens to the mat (`camera_height` in `table.json` if yours differs) |
| Camera position | Over the arm's centre line, 17 cm in front of the base, lens straight down, arm at the bottom of the picture |
| Stand's pole | Clamped on the table's side edge, at least 10 cm outside the mat |
| Mat | Taped flat on all four edges, the arm's base on its printed outline |
| Work zone | x 13–23 cm from the base, y −13 to +13 cm; parts and tray stay inside |
| Light | Even, from above or both sides; no bright spots on the markers |

Then run `./go.sh real`: it finds the overhead camera by itself and walks through the three checks in order.
