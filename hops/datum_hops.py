"""DATUM Hops server - runs the tile setout solver OUTSIDE Grasshopper.

Grasshopper only sends the room curve + slider values through a Hops component
and draws what comes back. The heavy search runs here, in normal Python, on
all CPU cores, with caching (Style / Anchor changes only re-score).

Run:   python datum_hops.py         (leave the window open)
Hops:  path = http://127.0.0.1:5000/datum
"""
import math
import multiprocessing
import os

from flask import Flask
import ghhops_server as hs
import rhino3dm

import datum_core as dc

app = Flask(__name__)
hops = hs.Hops(app)

LIST = hs.HopsParamAccess.LIST

# colours (same as the Grasshopper version)
FULL_A, FULL_B = (226, 243, 233), (206, 232, 218)
CUT_A, CUT_B = (252, 214, 140), (242, 198, 118)
SLIVER_COL = (220, 50, 50)


# ---------------------------------------------------------------- rhino3dm helpers
def curve_points(c):
    """Room curve -> list of (x, y). Polylines exactly, curves sampled finely."""
    try:
        if isinstance(c, rhino3dm.PolylineCurve):
            return [(c.Point(i).X, c.Point(i).Y) for i in range(c.PointCount)]
    except Exception:
        pass
    try:
        ok, pl = c.TryGetPolyline()
        if ok:
            return [(pl[i].X, pl[i].Y) for i in range(pl.Count)]
    except Exception:
        pass
    try:
        if isinstance(c, rhino3dm.NurbsCurve) and c.Degree == 1:
            return [(c.Points[i].X, c.Points[i].Y) for i in range(len(c.Points))]
    except Exception:
        pass
    d = c.Domain
    n = 720
    return [(c.PointAt(d.T0 + (d.T1 - d.T0) * k / n).X, c.PointAt(d.T0 + (d.T1 - d.T0) * k / n).Y)
            for k in range(n)]


def polyline(poly, dx=0.0, dy=0.0, z=0.0):
    pts = [rhino3dm.Point3d(x + dx, y + dy, z) for x, y in poly]
    pts.append(rhino3dm.Point3d(poly[0][0] + dx, poly[0][1] + dy, z))
    try:
        return rhino3dm.Curve.CreateControlPointCurve(pts, 1)
    except Exception:
        pl = rhino3dm.Polyline()
        for p in pts:
            pl.Add(p.X, p.Y, p.Z)
        try:
            return pl.ToPolylineCurve()
        except Exception:
            return pl.ToNurbsCurve()


def rgb(c):
    return "{},{},{}".format(*c)


# ---------------------------------------------------------------- the component
@hops.component(
    "/datum",
    name="DATUM",
    description="Design-led tile setout: tests every start position outside Grasshopper.",
    inputs=[
        hs.HopsCurve("Room", "R", "Closed room outline (mm, flat, X/Y aligned)"),
        hs.HopsNumber("Tile X", "TX", "Tile size X (mm)"),
        hs.HopsNumber("Tile Y", "TY", "Tile size Y (mm)"),
        hs.HopsNumber("Grout", "G", "Grout joint (mm)"),
        hs.HopsNumber("Sliver Limit", "SL", "Cuts narrower than this count as slivers (mm)"),
        hs.HopsNumber("Style", "S", "0 = fewest cuts (efficiency), 1 = most even cuts (aesthetics)"),
        hs.HopsNumber("Anchor Weight", "AW", "0 = ignore anchor, 1 = anchor decides"),
        hs.HopsPoint("Anchor", "A", "Point the grid should line up with (door, centre...)"),
        hs.HopsBoolean("Centre Mode", "CM", "True = centre a tile on the anchor, False = a joint"),
        hs.HopsNumber("Offset X", "OX", "Manual grid shift X (mm)"),
        hs.HopsNumber("Offset Y", "OY", "Manual grid shift Y (mm)"),
        hs.HopsBoolean("Use Best", "B", "True = DATUM best, False = manual offsets"),
        hs.HopsBoolean("Rotate Tiles", "Rot", "True = also test the tile turned 90 degrees"),
    ],
    outputs=[
        hs.HopsString("Report", "Rep", "Comparison table"),
        hs.HopsNumber("Score", "Sc", "Score of the chosen layout"),
        hs.HopsCurve("Preview", "P", "Before | After | Heatmap outlines (feed Boundary Surfaces)", access=LIST),
        hs.HopsString("Colours", "C", "One colour per preview outline (r,g,b)", access=LIST),
        hs.HopsCurve("Tiles", "T", "Chosen layout only, in the room (for baking)", access=LIST),
        hs.HopsString("Tile Kind", "K", "full / cut / sliver per tile", access=LIST),
        hs.HopsPoint("Start Point", "SP", "Where to start tiling: corner of the first full tile", access=LIST),
        hs.HopsString("Labels", "L", "Titles for the three columns", access=LIST),
        hs.HopsPoint("Label Points", "LP", "Where each label goes", access=LIST),
        hs.HopsNumber("Label Size", "LS", "Text height for Text Tag 3D"),
        hs.HopsNumber("Best X", "BX", "Best grid shift X (mm)"),
        hs.HopsNumber("Best Y", "BY", "Best grid shift Y (mm)"),
        hs.HopsString("Cut List", "CL", "Site cut list (CSV text, also saved as datum_cutlist.csv)"),
    ],
)
def datum(room, tile_x, tile_y, grout, sliver, style, anchor_w, anchor, centre_mode,
          manual_x, manual_y, use_best, rotate):
    tx, ty, g, lim = float(tile_x), float(tile_y), float(grout or 0), float(sliver or 0)
    anc = (anchor.X, anchor.Y) if anchor is not None else None
    res = dc.solve_auto(curve_points(room), tx, ty, g, lim, rotate=bool(rotate),
                   style=float(style), anchor_w=float(anchor_w), anchor=anc,
                   centre=bool(centre_mode), manual_x=float(manual_x or 0),
                   manual_y=float(manual_y or 0), use_best=bool(use_best))
    R = res["room"]
    W, H = R.x1 - R.x0, R.y1 - R.y0
    M = max(W, H)
    colw = max(W, 0.6 * M) + 0.15 * M      # one column of the side-by-side view

    preview, colours, tiles, kinds = [], [], [], []

    def add_layout(m, dx, keep, dims):
        for poly, kind, even in dc.layout_pieces(R, m["ox"], m["oy"], dims[0], dims[1], g, lim):
            col = {"full": FULL_A if even else FULL_B,
                   "cut": CUT_A if even else CUT_B,
                   "sliver": SLIVER_COL}[kind]
            preview.append(polyline(poly, dx))
            colours.append(rgb(col))
            if keep:
                tiles.append(polyline(poly))
                kinds.append(kind)

    add_layout(res["rule"], -colw, False, res["rule_dims"])        # BEFORE (left), tile as drawn
    add_layout(res["chosen"], 0.0, True, (res["tx"], res["ty"]))   # AFTER (maybe turned 90 deg)
    marks, first = dc.first_tile_marker(res, M / 30.0)   # start point on the floor plan
    heat, info = dc.start_map(res, colw)                  # start map in the room's shape (right)
    heat.append(([(x + colw, y) for x, y in R.pts], (40, 40, 40), 0.5))   # dark outline under it
    for poly, col, z in marks + heat:
        preview.append(polyline(poly, 0.0, 0.0, z))
        colours.append(rgb(col))
    best_pts = [rhino3dm.Point3d(first[0], first[1], 0)]

    so = res["score_of"]
    ch, rule = res["chosen"], res["rule"]

    def summary(m):
        return "{} tiles, {} cuts, {} slivers".format(m["tiles"], m["cuts"], m["slivers"])
    txt = min(0.035 * M, 0.95 * colw / 21.5)
    ty1 = R.y1 + 2.6 * txt
    ty2 = R.y1 + 0.8 * txt
    labels = ["BEFORE: site rule ({})".format(res["rule_name"]), summary(rule),
              ("AFTER: DATUM" + (" (tile turned 90 deg)" if res.get("rotated") else "")) if res["use_best"]
              else "MANUAL LAYOUT", summary(ch),
              "WHERE TO START TILING",
              "green = fewest slivers ({}), amber = 1-2 more, red = 3+ more. Start {:.0f} mm from left, {:.0f} mm from bottom".format(
                  info["s_lo"], info["from_left"], info["from_bottom"])]
    lpts = [rhino3dm.Point3d(R.x0 - colw, ty1, 0), rhino3dm.Point3d(R.x0 - colw, ty2, 0),
            rhino3dm.Point3d(R.x0, ty1, 0), rhino3dm.Point3d(R.x0, ty2, 0),
            rhino3dm.Point3d(R.x0 + colw, ty1, 0), rhino3dm.Point3d(R.x0 + colw, ty2, 0)]

    csv = dc.cut_list_csv(res)
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "datum_cutlist.csv"), "w") as f:
            f.write(csv)
    except Exception:
        pass
    px, py = res["tx"] + g, res["ty"] + g
    b = res["best"]
    bx = b["ox"] - px if b["ox"] > px / 2 else b["ox"]
    by = b["oy"] - py if b["oy"] > py / 2 else b["oy"]
    return (dc.report(res), round(max(0.0, so(ch)), 1), preview, colours, tiles, kinds,
            best_pts, labels, lpts, txt, round(bx, 1), round(by, 1), csv)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    print("DATUM Hops server: http://127.0.0.1:5000/datum  (Ctrl+C to stop)")
    app.run(host="127.0.0.1", port=5000, debug=False)
