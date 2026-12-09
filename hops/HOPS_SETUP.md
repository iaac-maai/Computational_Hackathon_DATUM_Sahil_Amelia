# DATUM on Hops - setup (5 min)

The solver now runs OUTSIDE Grasshopper, in a small local Python server.
Grasshopper only sends the room + slider values (Hops component) and draws the result.

## 1. Install (once)
Open **Anaconda Prompt** (or any terminal) in this `hops` folder:

    pip install -r requirements.txt

## 2. Start the server (every session)

    python datum_hops.py

Leave the window open. It prints: `DATUM Hops server: http://127.0.0.1:5000/datum`

## 3. Grasshopper
1. Rhino: `PackageManager` -> search **Hops** -> Install (skip if you already have it). Restart Rhino.
2. In Grasshopper: Params tab -> Util -> **Hops**. Right-click it -> Path -> `http://127.0.0.1:5000/datum`
3. It grows 13 inputs: wire the same sliders as before (Room, Tile X, Tile Y, Grout, Sliver Limit,
   Style, Anchor Weight, Anchor, Centre Mode, Offset X, Offset Y, Use Best) + a Boolean Toggle for Rotate Tiles.
4. Right-click Hops -> tick **Asynchronous** (canvas never freezes) and **Cache In Memory**.
5. Display:
   - `Preview` -> **Boundary Surfaces** -> **Custom Preview** (Geometry); `Colours` -> Custom Preview (Material)
   - `Labels` + `Label Points` + `Label Size` -> **Text Tag 3D**
   - `Report` -> **Panel**
   - `Cut List` -> **Panel** (also saved next to the server as `datum_cutlist.csv`, opens in Excel)
6. Turn off / disable the old DATUM Python component.

## What changed
- Same maths, same results (checked against the Grasshopper script on 5 room types: 0 differences).
- Faster: each column of the room is clipped once and reused; all CPU cores; cached re-scoring.
- 1,600 start positions for every room (the old script dropped to 576 for curved rooms).
- Start map, drawn in the room's own shape: every spot = a possible starting point for the tiling.
  Colour = slivers if the first tile starts there (green = fewest possible, amber = 1-2 more, red = 3+ more).
  It repeats every tile, because starting one tile further along gives the same layout.
  Blue cross = DATUM's starting point (first full tile nearest the bottom-left), also on the floor plan,
  and the report says "START HERE: ... mm from the left-most wall, ... mm from the bottom-most wall".
  With Use Best = False, a black square shows the manual start: move Offset X/Y into green and the slivers go.
- Rotate Tiles: for non-square tiles, DATUM also tests the tile turned 90 degrees and keeps the better one
  (fewer slivers first, then score). The BEFORE always uses the tile as drawn.
- Cut List: full tiles, cut tiles grouped by size (rounded to 5 mm), slivers flagged, waste %, and how many
  to order including 10 % spare.
