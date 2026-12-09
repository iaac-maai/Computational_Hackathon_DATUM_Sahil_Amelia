<h1 align="center">DATUM</h1>

<p align="center">
Finds where the first tile goes, so the walls don't end in slivers<br>
Sahil Khan · Amelia Courtney<br>
IAAC MaAI · Computational Design hackathon · 2026
</p>

<p align="center">
<a href="Datum_v03.gh"><img alt="Rhino 8" src="https://img.shields.io/badge/Rhino-8-1C2120?style=flat-square&logo=rhinoceros&logoColor=white"></a>
<a href="Datum_v03.gh"><img alt="Grasshopper definition with Hops" src="https://img.shields.io/badge/Grasshopper-+_Hops-1C2120?style=flat-square"></a>
<a href="datum.py"><img alt="Python 3 solver" src="https://img.shields.io/badge/Python_3-solver_on_all_cores-1C2120?style=flat-square&logo=python&logoColor=white"></a>
<a href="#where-it-works-and-where-it-breaks"><img alt="21 test rooms" src="https://img.shields.io/badge/tested-21_rooms-1C2120?style=flat-square"></a>
<a href="docs/DATUM_film.mp4"><img alt="Film, 69 seconds" src="https://img.shields.io/badge/film-69_s-88F9C0?style=flat-square"></a>
</p>

DATUM is a design tool for Rhino 8 and Grasshopper. Give it a room outline and a tile, and it tests hundreds of positions for the tile grid, cuts every tile to the real walls, and picks the layout that leaves the fewest thin slivers. It works on any room shape: rectangles, L-shapes, angled walls, arches and free-form rooms.

**[Watch the film](docs/DATUM_film.mp4)** · [demo walkthrough](docs/DATUM_demo.mp4) · [see it live](#live-in-grasshopper) · [how to use it](#how-to-use-it) · [how it works](#how-it-works) · [where it breaks](#where-it-works-and-where-it-breaks)

![DATUM at work: a free-form room is drawn, a tile grid slides across it while a heatmap of 576 tested start positions fills in, the usual corner start leaves 10 red slivers at the walls, and DATUM picks the position marked in blue and leaves 7, the minimum for that shape](docs/hero.svg)

<p align="center"><b>Shift the grid, cut every tile, score, pick. The designer decides.</b></p>

## The problem

Watch someone set out marble by hand and you see that the costly decision comes first: where the grid starts. On site the rule is simple: start from a corner, or centre a tile in the room. In a rectangular room that works. In an L-shape, a corridor, an arched or a free-form room, the same rule leaves narrow strips at the walls. These slivers are slow to cut, crack easily and look wrong, and nobody sees them until the tiles are on the floor.

## What it does

For one room and one tile, DATUM:

- shifts the tile grid across one full tile in small steps, up to 1,600 start positions, then refines the best one in 3 mm steps;
- cuts every tile to the real room outline, curves included, and measures each piece: full, cut, or a sliver under the limit you set;
- scores each layout with your priorities: fewer tiles and cuts, nicer cuts, or a tile lined up with a door or a feature;
- shows the best layout on the room in Rhino, next to the usual site rule, with a **start map**: the room coloured by how many slivers you get if the first tile starts on that spot;
- for rectangular tiles (300 × 600), tests the tile both ways round and keeps the better one;
- writes a **cut list**: full tiles, cuts grouped by size, slivers, waste, and how many tiles to order with 10 % spare (`datum_cutlist.csv`, opens in Excel);
- writes a short report: tiles, cuts, slivers and smallest cut for each layout, and where to start on site ("first full tile corner 564 mm from the left-most wall, 889 mm from the bottom-most wall");
- warns when the input is wrong: an open or self-crossing outline, walls not aligned to X/Y, a file not in millimetres.

## DATUM in Rhino

![A tour of DATUM in Rhino: a free-form room before and after, its heatmap, a narrow corridor, a 20 by 20 metre hall and a close-up of its corner, an arched room, an L-shaped room where the corner start is already best, and a rotated room where DATUM breaks](docs/tour.gif)

<sub>Captured from Rhino 8 on the test rooms. Left: the site rule. Middle: DATUM. Right: the heatmap. Green tiles are full, orange are cut, red are slivers.</sub>

### Live in Grasshopper

![DATUM live in Grasshopper: the tile size, sliver limit and Style sliders are moved one at a time, and the Rhino viewport re-solves each time. Changing the tile to 346 by 600 mm gives 18 slivers with the site rule and 15 with DATUM; 795 by 449 mm gives 12 and 7; a 98 mm sliver limit gives 6 and 2; Style 0 and 1 move the picked start position on the heatmap](docs/live.gif)

<sub>Recorded on the free-form room: a slider moves on the right and the layout, the before/after counts and the heatmap re-solve in Rhino. Nothing is staged; every frame is the real definition running.</sub>

## How it works

![How DATUM works in three steps: 01 the tile grid slides across the room through hundreds of start positions; 02 a tile crossing the wall is cut, and the 140 mm piece left is under the 200 mm limit, so it turns red as a sliver; 03 bars for the corner start, the centred start and DATUM grow, and DATUM is picked](docs/steps.svg)

The solver runs **outside Grasshopper**, as a small Python server that Grasshopper calls through **Hops** (see [Run it with Hops](#run-it-with-hops)). The original one-component version, [`datum.py`](datum.py), is kept as well and gives the same results.

1. **Check and prepare.** Read the inputs, warn about bad geometry, turn curved walls into short straight segments (0.5 mm tolerance). The pitch is tile + grout.
2. **Test positions.** Shift the grid in steps across one pitch. Cut each tile to the room outline (Sutherland–Hodgman clipping) and count tiles, cuts and slivers. A piece's usable size is its area divided by its longest side. Results are cached, so the priority sliders re-score instantly.
3. **Score and pick.** Efficiency (fewer tiles, fewer cuts) and aesthetics (even cuts, no tiny pieces) are blended by **Style**, the anchor by **Anchor Weight**, and every avoidable sliver costs 15 points. Slivers that the room shape makes unavoidable are not counted against any layout.

4. **Show where to start.** A start position is where the first tile's corner sits, and moving it by one full tile gives the same layout, so every start lies within one tile. The start map paints that result across the room: mint = fewest slivers, indigo = one or two more, dark red = three or more. It repeats every tile.

On the canvas the definition reads left to right: **inputs** (blue) → **DATUM** (orange) → **display** (purple).

### Run it with Hops

Running the search inside Grasshopper made the canvas heavy, so it now runs as a separate Python process. Same maths, same answers (checked against the Grasshopper script on five room types: zero differences), but faster:

- each column of the room is clipped once and reused for every start position, instead of re-clipping the whole outline for every tile (about 10× faster per layout on curved rooms);
- the search uses every CPU core, and curved rooms get all 1,600 start positions instead of 576;
- the results are cached, so the Style and Anchor sliders re-score in about 0.05 s;
- Hops runs asynchronously, so the Grasshopper canvas never freezes.

```
cd hops
pip install -r requirements.txt
python datum_hops.py          # leave it running: http://127.0.0.1:5000/datum
```

In Grasshopper, add a **Hops** component (Params → Util), set its path to `http://127.0.0.1:5000/datum`, and wire the same sliders as before, plus a toggle for **Rotate Tiles**. Full steps in [`hops/HOPS_SETUP.md`](hops/HOPS_SETUP.md). If `rhino3dm` fails to load on Anaconda with a DLL error, `pip install "rhino3dm==8.9.0"` fixes it.

## How to use it

1. Rhino 8, file units in **millimetres**. Draw the room floor as one closed, flat curve in the Top view.
2. Open [`Datum_v03.gh`](Datum_v03.gh). Right-click **Room** → **Set one Curve** → click the outline.
3. Optional: set an **Anchor** point, for example the middle of a door.
4. Set the tile size, grout, sliver limit and priorities. Keep **Use Best** on.
5. Read the coloured tiles, the before/after copy, the heatmap and the report. Bake the **Custom Preview** to keep the layout.

| Input | Meaning | Default |
| --- | --- | --- |
| Room | Floor outline, one closed planar curve | – |
| Tile X / Tile Y | Tile size, mm | 600 / 600 |
| Grout | Joint width, mm | 3 |
| Sliver Limit | Cut pieces narrower than this are slivers, mm | 200 |
| Style | 0 = fewer tiles and cuts, 1 = nicer cuts | 0.44 |
| Anchor / Anchor Weight | Point to line the grid up with, and how much it matters | – / 0.27 |
| Centre Mode | Tile centre (True) or grout cross (False) on the anchor | False |
| Use Best | Show DATUM's layout (True) or the manual one (False) | True |
| Offset X / Y | Manual start position, used when Use Best is off | 597 / 372 |

## Where it works and where it breaks

21 test rooms, none crashed. When the simple site rule is already the best, DATUM keeps it.

| Test | Result | Verdict |
| --- | --- | --- |
| Free-form room 5.8 × 4.2 m | corner start 10 slivers → DATUM 7, the minimum for that shape | Works |
| Corridor 0.9 × 8 m | 2 slivers → 0 | Works |
| Hall 20 × 20 m, 1,156 tiles | 67 slivers → 0, about 2 s | Works |
| Arched wall | same counts, more even cuts | Works |
| L-shape, rectangle, room away from 0,0 | correct; keeps the site rule when it is already best | Works |
| Tiny room, tile bigger than the room, 1200 mm tiles, zero grout, mosaic | correct | Works |
| 300 × 600 tiles | tests both orientations and keeps the better one | Works |
| Rotated room | the grid stays along X/Y, slivers remain | Breaks, warns |
| Outline that crosses itself, file in cm | results unreliable | Breaks, warns |
| Room with a column or hole | only one outline is read | Breaks |
| Curved cuts | counted the same as straight cuts, though slower on site | Limit |

The score is DATUM's own design objective, not a building standard. "Best" means the best of the positions tested, under the weights the designer chose.

## Deliverables (course brief)

| Deliverable | Where |
| --- | --- |
| Presentation | [`docs/presentation/DATUM_slides.pdf`](docs/presentation/DATUM_slides.pdf), 13 slides |
| GitHub repo | this repository |
| Documentation | this README and the process document, [`docs/DATUM_process.pdf`](docs/DATUM_process.pdf) |
| Video | [`docs/DATUM_film.mp4`](docs/DATUM_film.mp4), 69 s film; [`docs/DATUM_demo.mp4`](docs/DATUM_demo.mp4), 105 s walkthrough with captions; the tool in use: [live in Grasshopper](#live-in-grasshopper) |

## Files

| File | What it is |
| --- | --- |
| [`Datum_v03.gh`](Datum_v03.gh) | The Grasshopper definition |
| [`datum.py`](datum.py) | The original script inside the DATUM component (one-component version) |
| [`hops/`](hops/) | The Hops version: `datum_core.py` (solver), `datum_hops.py` (server), setup notes |
| [`docs/`](docs/) | Film, demo video, live recording, process document, slides, animations |
| [`LICENSE`](LICENSE) | MIT license |

## License

Released under the [MIT License](LICENSE). Copyright (c) 2026 Sahil Khan and Amelia Courtney. It covers the code, the Grasshopper definition and everything in `docs/`.
