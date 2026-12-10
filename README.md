<h1 align="center">DATUM</h1>

<p align="center">
Finds where the first tile goes, so the walls don't end in slivers<br>
Sahil Khan · Amelia Courtney<br>
IAAC MaAI · Computational Design hackathon · 2026
</p>

<p align="center">
<a href="Datum_v03.gh"><img alt="Rhino 8" src="https://img.shields.io/badge/Rhino-8-01010D?style=flat-square&logo=rhinoceros&logoColor=white"></a>
<a href="Datum_v03.gh"><img alt="Grasshopper definition with Hops" src="https://img.shields.io/badge/Grasshopper-+_Hops-01010D?style=flat-square"></a>
<a href="datum.py"><img alt="Python 3 solver" src="https://img.shields.io/badge/Python_3-solver_on_all_cores-01010D?style=flat-square&logo=python&logoColor=white"></a>
<a href="#where-it-works-and-where-it-breaks"><img alt="21 test rooms" src="https://img.shields.io/badge/tested-21_rooms-01010D?style=flat-square"></a>
<a href="docs/DATUM_film.mp4"><img alt="Film, 76 seconds" src="https://img.shields.io/badge/film-76_s-88F9C0?style=flat-square"></a>
</p>

DATUM is a design tool for Rhino 8 and Grasshopper. Give it a room outline and a tile, and it tests hundreds of positions for the tile grid, cuts every tile to the real walls, and picks the layout that leaves the fewest thin slivers. It works on any room shape: rectangles, L-shapes, angled walls, arches and free-form rooms.

**[Watch the film](docs/DATUM_film.mp4)** · [demo walkthrough](docs/DATUM_demo.mp4) · [see it live](#live-in-grasshopper) · [how to use it](#how-to-use-it) · [how it works](#how-it-works) · [where it breaks](#where-it-works-and-where-it-breaks)

![DATUM at work: a free-form room is drawn, a tile grid slides across it while a heatmap of 1,600 tested start positions fills in, the usual corner start leaves 10 red slivers at the walls, and DATUM picks the best position and leaves 7, the minimum for that shape](docs/hero.svg)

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

## DATUM on the test rooms

![A tour of DATUM on eight test rooms: a free-form room before and after with its start map, a narrow corridor, a 20 by 20 metre hall and a close-up of its corner, an arched room, an L-shaped room where the site rule is already best, 300 by 600 tiles tested both ways round, and a rotated room where DATUM breaks](docs/tour.gif)

<sub>Drawn straight from the solver on the test rooms. Left: the site rule. Middle: DATUM. Right: the start map, where green means start here, lilac one or two more slivers, pale red three or more, and + is DATUM's start point. Mint tiles are full, indigo are cut, red are slivers.</sub>

### Live in Grasshopper

![DATUM live in Grasshopper: the tile size, sliver limit and Style sliders are moved one at a time, and the Rhino viewport re-solves each time. Changing the tile to 346 by 600 mm gives 18 slivers with the site rule and 15 with DATUM; 795 by 449 mm gives 12 and 7; a 98 mm sliver limit gives 6 and 2; Style 0 and 1 move the picked start position on the heatmap](docs/live.gif)

<sub>Recorded on the free-form room: a slider moves on the right and the layout, the before/after counts and the heatmap re-solve in Rhino. Nothing is staged; every frame is the real definition running. Recorded with the original one-component version, before the colour update: orange tiles are cuts and the square is the earlier heatmap.</sub>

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

Open [`Datum_v04_hops.gh`](Datum_v04_hops.gh): it is already wired, with the Hops component pointed at `http://127.0.0.1:5000/datum`, a **Rotate Tiles** toggle, the preview, labels, report and cut list. Set **Room** to your outline as before. Full steps in [`hops/HOPS_SETUP.md`](hops/HOPS_SETUP.md). If `rhino3dm` fails to load on Anaconda with a DLL error, `pip install "rhino3dm==8.9.0"` fixes it.

## Technical notes

**Data flow.** Grasshopper holds only the sliders and the drawing. On every slider change the Hops component sends the room curve and the values as JSON over HTTP to `datum_hops.py` on `localhost:5000` (Flask + `ghhops-server`, geometry as `rhino3dm`). The server turns the curve into points (polylines exactly; curves sampled and simplified) and calls `datum_core.solve_auto`. The answer goes back as curves, colour strings, the report and the cut list.

**Search space.** A layout is fixed by its offset (ox, oy) inside one pitch (tile + grout), because shifting by a whole pitch gives the same layout. DATUM samples 40 × 40 = 1,600 offsets, then refines the best one in 3 mm steps (about 120 more layouts). For rectangular tiles it runs the search again with the tile turned 90° and keeps the result with fewer slivers, then the higher score.

**Measuring a layout.** For each X offset the room outline is clipped once to every tile column (Sutherland–Hodgman against a vertical strip). Those strips are reused for all 40 Y offsets, where each tile only needs a clip in Y. Inside a rectangular strip, whole tiles are counted without clipping. Each piece gets its area and bounding box; usable size = area / longest side; a piece within (tile + 1 mm) of a full tile is full, below the sliver limit it is a sliver, otherwise a cut. Specks under 1 mm² are ignored.

**Score.** Efficiency E = 0.7·tiles + 0.3·cuts, each relative to the best and worst in this room. Aesthetics A = ½ cut uniformity (spread of cut sizes per direction) + ½ cut size (smallest cut / half a tile). Base = Style·A + (1 − Style)·E, blended with the anchor term by Anchor Weight, × 100, minus 15 per sliver above the room's unavoidable minimum. The weights are design choices, not a standard.

**Performance** (one core, same machine, `600 × 600` tiles):

| Room | Grasshopper script | Hops solver |
| --- | --- | --- |
| Free-form room, per layout | 6.6 ms | 0.44 ms (15×) |
| Free-form room, full search | 576 layouts, 3.8 s | 1,600 layouts, 0.7 s |
| 20 × 20 m hall | 1,600 layouts, 1.5 s | 1,600 layouts, 0.9 s |
| Change Style or Anchor | re-score | 0.08 s (cached) |

The server spreads the X offsets over a process pool (all cores but one), so wall time drops further on a multi-core PC.

**Validation.** The new solver was compared with the original Grasshopper script on 300 random layouts across 5 rooms (free-form, blob, rectangle, L-shape, 20 × 20 m hall): tiles, cuts, slivers, smallest cut and cut sizes all identical. The free-form room still gives 10 → 7 slivers and the hall 67 → 0.

**Start map.** Each spot of the floor is coloured by the slivers of the layout whose tile corner sits there (offset = position mod pitch), taking the best start inside each display cell: mint = the room's minimum, indigo = one or two more, dark red = three or more.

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

## Future work

**Next steps for the tool itself:** align the grid with the main wall for rotated rooms; read every outline so columns and holes work; weight curved and notched cuts by the time they take on site; pair off-cuts that come from the same tile so the order count is real, not worst case.

**Beyond one room** (from the review feedback):

- **Predict the start.** For one room DATUM computes the best start exactly, because 1,600 positions take under a second. Across a whole building, with tiles lining up through doorways, patterns and rotations, the search grows fast. The plan: run DATUM on thousands of room shapes, train a model on its own results to predict good starting points from the room's shape, and let DATUM verify the positions near each prediction.
- **Pattern the floor with [Monoceros](https://monoceros.sub.digital/)** (Wave Function Collapse). DATUM fixes where the grid starts; Monoceros decides which tile goes in each cell from adjacency rules: borders along walls, corner pieces, inlays, mixed formats, material changes at doorways.
- **Go beyond the grid with [Wasp](https://www.food4rhino.com/app/wasp)** (discrete aggregation). Herringbone, hexagons and modular stone pieces connect part to part rather than sitting on a square grid. Wasp generates the options; DATUM's clipping and sliver score judge each one against the walls.

Neither plugin optimises on its own: they generate layouts from rules. Scoring every option and picking the best stays DATUM's job.

## Deliverables (course brief)

| Deliverable | Where |
| --- | --- |
| Presentation | [`docs/presentation/DATUM_slides.pdf`](docs/presentation/DATUM_slides.pdf), 15 slides |
| GitHub repo | this repository |
| Documentation | this README and the process document, [`docs/DATUM_process.pdf`](docs/DATUM_process.pdf) |
| Video | [`docs/DATUM_film.mp4`](docs/DATUM_film.mp4), 76 s film; [`docs/DATUM_demo.mp4`](docs/DATUM_demo.mp4), 105 s walkthrough with captions; the tool in use: [live in Grasshopper](#live-in-grasshopper) |

## Files

| File | What it is |
| --- | --- |
| [`Datum_v04_hops.gh`](Datum_v04_hops.gh) | The Grasshopper definition, solver through Hops (start the server first) |
| [`Datum_v03.gh`](Datum_v03.gh) | The original one-component definition, no server needed |
| [`datum.py`](datum.py) | The original script inside the DATUM component (one-component version) |
| [`hops/`](hops/) | The Hops version: `datum_core.py` (solver), `datum_hops.py` (server), setup notes |
| [`docs/`](docs/) | Film, demo video, live recording, process document, slides, animations |
| [`LICENSE`](LICENSE) | MIT license |

## License

Released under the [MIT License](LICENSE). Copyright (c) 2026 Sahil Khan and Amelia Courtney. It covers the code, the Grasshopper definition and everything in `docs/`.
