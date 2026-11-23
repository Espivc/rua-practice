# Hardware: what to bring and what to print

The organisers provide the SO-101 arm only. Everything else on this page we bring.

## Buy (3 items, about S$51 estimated)

| Item | Qty | Spec | Notes |
| --- | --- | --- | --- |
| Overhead boom stand | 1 | Desk clamp onto the table edge (opens 5 cm or more), pole 70 cm or more above the table, boom reaching 35–45 cm out, **comes with its own ball head and 1/4"-20 screw** | With a ball head, nothing else is needed to point the camera straight down. Rigid beats tall: a gooseneck wobbles. |
| Small G-clamps | 2 | Opening 5 cm or more | Hold the arm's base on its printed outline, in case none are provided. |
| USB extension cable | 1 | USB 2.0, A-male to A-female, 1.5–2 m | Only if the camera's cable doesn't reach the laptop once the stand is set up. Try first. |

## 3D print (8 parts, no stickers)

STL files are in [`cad/stl/`](../cad/stl). They are made from the sizes in `table.json` by [`cad/make_stl.py`](../cad/make_stl.py), so if the part size ever changes, change `table.json` and run the script again: the robot and the prints stay in step.

| Part | Qty | File | Colour |
| --- | --- | --- | --- |
| Plain part | 4 | `part_cube_40mm.stl` | Yellow |
| Reject part | 2 | `part_cube_marked_40mm.stl` | Yellow, then **red** from 40.0 mm |
| Odd part (never seen before) | 1 | `part_cube_marked_40mm.stl` | Yellow, then **blue** from 40.0 mm |
| Reject tray | 1 | `reject_tray_110mm.stl` | Any colour except yellow |

**The colour marks.** The marked cube has a 20 mm square raised 1 mm on top. In the slicer, add a filament (colour) change at 40.0 mm on the layer slider (Bambu Studio, PrusaSlicer and Cura all have it): the cube prints yellow and the square prints in the new colour. Print both reject parts in one job.

**Why yellow.** The code finds each part's exact centre by its colour on the grey mat (`showme/refine.py`). White, grey or black parts would make the robot less accurate. Any strong colour works; yellow stands out most from red and blue marks.

**Print settings.** PLA, 15% infill for the cubes, flat side down, no supports. The tray fits a 220 mm bed. Print one cube first and check it with the vision test before printing the rest:

```bash
uv run python show_me_once.py vision-test --camera usb:1
```

`camera_bracket_L.stl` is a spare, for a stand that has no ball head (it needs two 1/4"-20 screws).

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
- PLA filament in yellow, red and blue, plus a colour for the tray.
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
