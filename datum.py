"""DATUM Optimizer - finds the best tile setout for any room shape.

1. Every tile cell of every candidate layout is clipped against the real room outline.
2. Each layout is measured: stock tiles, cuts, slivers, smallest cut, cut uniformity.
3. Each layout is scored with the designer's priorities (Style, Anchor Weight).
4. The best grid layout is refined in 3 mm steps and drives the tile grid.
"""
import math


def poly_area(pts):
    a = 0.0
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        a += x1 * y2 - x2 * y1
    return abs(a) / 2.0


def clip_rect(poly, xmin, ymin, xmax, ymax):
    """Sutherland-Hodgman: clip polygon 'poly' by an axis-aligned rectangle."""
    def clip(pts, inside, cross):
        out = []
        n = len(pts)
        if n == 0:
            return out
        prev = pts[-1]
        pin = inside(prev)
        for cur in pts:
            cin = inside(cur)
            if cin:
                if not pin:
                    out.append(cross(prev, cur))
                out.append(cur)
            elif pin:
                out.append(cross(prev, cur))
            prev, pin = cur, cin
        return out

    def x_cross(xv):
        def f(p, q):
            t = (xv - p[0]) / (q[0] - p[0])
            return (xv, p[1] + t * (q[1] - p[1]))
        return f

    def y_cross(yv):
        def f(p, q):
            t = (yv - p[1]) / (q[1] - p[1])
            return (p[0] + t * (q[0] - p[0]), yv)
        return f

    pts = clip(poly, lambda p: p[0] >= xmin, x_cross(xmin))
    pts = clip(pts, lambda p: p[0] <= xmax, x_cross(xmax))
    pts = clip(pts, lambda p: p[1] >= ymin, y_cross(ymin))
    pts = clip(pts, lambda p: p[1] <= ymax, y_cross(ymax))
    return pts


def point_in_poly(x, y, poly):
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def crosses_itself(poly):
    """True when two non-neighbouring walls of the outline cross each other."""
    def ccw(a, b, c):
        return (c[1] - a[1]) * (b[0] - a[0]) - (b[1] - a[1]) * (c[0] - a[0])
    n = len(poly)
    if n > 400:
        return False      # very dense curves: skip the check (too slow, and rarely needed)
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            c, d = poly[j], poly[(j + 1) % n]
            if (ccw(a, b, c) * ccw(a, b, d) < 0) and (ccw(c, d, a) * ccw(c, d, b) < 0):
                return True
    return False


class Room(object):
    """Room outline as a list of (x, y) points, plus helpers."""

    def __init__(self, pts):
        self.pts = pts
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        self.x0, self.x1, self.y0, self.y1 = min(xs), max(xs), min(ys), max(ys)
        self.area = poly_area(pts)
        self.is_box = (len(pts) == 4 and abs(self.area - (self.x1 - self.x0) * (self.y1 - self.y0)) < 1.0)
        self.edges = [(pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))]

    def cell_fully_inside(self, xa, ya, xb, yb):
        """True when a tile cell lies completely inside the room (no clipping needed)."""
        if self.is_box:   # rectangle room: a simple bounds check is enough
            return xa >= self.x0 and xb <= self.x1 and ya >= self.y0 and yb <= self.y1
        for cx, cy in ((xa, ya), (xb, ya), (xb, yb), (xa, yb)):
            if not point_in_poly(cx, cy, self.pts):
                return False
        for (p, q) in self.edges:   # no wall may pass through the cell
            if max(p[0], q[0]) <= xa or min(p[0], q[0]) >= xb:
                continue
            if max(p[1], q[1]) <= ya or min(p[1], q[1]) >= yb:
                continue
            return False
        return True


def measure(room, ox, oy, tx, ty, g, lim):
    """Raw facts about one layout: pieces, full tiles, slivers, cut sizes."""
    px, py = tx + g, ty + g
    tile_area = tx * ty
    gx = room.x0 + ox - px
    gy = room.y0 + oy - py
    nx = int((room.x1 - gx) / px) + 1
    ny = int((room.y1 - gy) / py) + 1
    pieces = full = slivers = 0
    min_cut = min(tx, ty)
    x_cuts, y_cuts = [], []
    for i in range(nx):
        xa = gx + i * px
        xb = xa + tx
        if xb <= room.x0 or xa >= room.x1:
            continue
        for j in range(ny):
            ya = gy + j * py
            yb = ya + ty
            if yb <= room.y0 or ya >= room.y1:
                continue
            if room.cell_fully_inside(xa, ya, xb, yb):
                pieces += 1
                full += 1
                continue
            poly = clip_rect(room.pts, xa, ya, xb, yb)
            if len(poly) < 3:
                continue
            a = poly_area(poly)
            if a < 1.0:          # ignore specks smaller than 1 mm2
                continue
            wx = max(p[0] for p in poly) - min(p[0] for p in poly)
            wy = max(p[1] for p in poly) - min(p[1] for p in poly)
            pieces += 1
            if a >= tile_area - 1.0 * (tx + ty):
                full += 1
                continue
            usable = a / max(wx, wy)          # = narrow side for a rectangle piece
            min_cut = min(min_cut, usable)
            if usable < lim:
                slivers += 1
            if wx < tx - 1:
                x_cuts.append(wx)
            if wy < ty - 1:
                y_cuts.append(wy)
    return {"ox": ox, "oy": oy, "tiles": pieces, "cuts": pieces - full,
            "slivers": slivers, "min_cut": min_cut,
            "x_cuts": x_cuts, "y_cuts": y_cuts}


def uniformity(cuts, tile):
    """1 = all cut pieces along this direction are the same size, 0 = very different."""
    if len(cuts) < 2:
        return 1.0
    return max(0.0, 1.0 - (max(cuts) - min(cuts)) / tile)


def aesthetic(m, tx, ty):
    cut_size = min(1.0, m["min_cut"] / (0.5 * min(tx, ty)))
    balance = 0.5 * (uniformity(m["x_cuts"], tx) + uniformity(m["y_cuts"], ty))
    return 0.5 * balance + 0.5 * cut_size


def intent(room, ox, oy, tx, ty, g, anchor, centre):
    if anchor is None:
        return 1.0
    px, py = tx + g, ty + g

    def axis(a, lo, off, tile, pitch):
        ref = lo + off - pitch + (tile / 2.0 if centre else -g / 2.0)
        d = (a - ref) % pitch
        return min(d, pitch - d)

    dx = axis(anchor[0], room.x0, ox, tx, px) / (px / 2.0)
    dy = axis(anchor[1], room.y0, oy, ty, py) / (py / 2.0)
    return 1.0 - math.hypot(dx, dy) / math.sqrt(2)


def search(room, tx, ty, g, lim, steps):
    px, py = tx + g, ty + g
    return [measure(room, px * i / steps, py * j / steps, tx, ty, g, lim)
            for i in range(steps) for j in range(steps)]


def centre_offset(room, tx, ty, g):
    """Offset that centres a tile on the middle of the room (a common site rule)."""
    px, py = tx + g, ty + g
    cx = (room.x0 + room.x1) / 2.0
    cy = (room.y0 + room.y1) / 2.0
    ox = (cx - tx / 2.0 - room.x0 + px) % px
    oy = (cy - ty / 2.0 - room.y0 + py) % py
    return ox, oy


def frange(lo, hi, step):
    """Numbers from lo to hi (inclusive) in fixed steps."""
    out, v = [], lo
    while v <= hi + 1e-9:
        out.append(v)
        v += step
    return out


# =====================  GRASSHOPPER PART  =====================
import Rhino
import Rhino.Geometry as rg
import System.Drawing as sd
import scriptcontext as sc
try:
    import Grasshopper
except Exception:
    Grasshopper = None

SLIVER_PENALTY = 15  # points lost for every sliver (a design heuristic, not a standard)
warnings = []

# ---- 1. read and check the inputs ----
tx, ty = float(tile_x), float(tile_y)
g = float(grout) if grout is not None else 0.0
lim = float(sliver) if sliver is not None else 0.0
s_w = float(style) if style is not None else 0.5        # 1 = aesthetics, 0 = efficiency
a_w = float(anchor_w) if anchor_w is not None else 0.0  # importance of the anchor
centre = True if centre_mode is None else bool(centre_mode)
px, py = tx + g, ty + g                                  # pitch = tile + grout

if Rhino.RhinoDoc.ActiveDoc.ModelUnitSystem != Rhino.UnitSystem.Millimeters:
    warnings.append("File units are not millimetres - sizes and limits will be wrong.")
if not room.IsClosed:
    warnings.append("Room outline is not closed - close the curve first.")
if not room.IsPlanar():
    warnings.append("Room outline is not flat - results ignore its height.")

ok, pl = room.TryGetPolyline()
if not ok:  # curved walls: approximate with short straight segments
    ok, pl = room.ToPolyline(0.5, math.radians(2.0), 1.0, 0.0).TryGetPolyline()
pts = [(p.X, p.Y) for p in pl]
if len(pts) > 1 and pts[0] == pts[-1]:
    pts = pts[:-1]
R = Room(pts)

longest = max(R.edges, key=lambda e: math.hypot(e[1][0] - e[0][0], e[1][1] - e[0][1]))
ang = math.degrees(math.atan2(longest[1][1] - longest[0][1], longest[1][0] - longest[0][0])) % 90
if len(pts) <= 12 and 1.0 < ang < 89.0:   # only for straight-walled rooms
    warnings.append("Main walls are not aligned to X/Y - the grid stays world-aligned (known limit).")

if crosses_itself(pts):
    warnings.append("Room outline crosses itself - results are not reliable. Redraw it as one clean loop.")
if lim >= min(tx, ty):
    warnings.append("Sliver Limit is as big as the tile - every cut will count as a sliver.")

STEPS = 40 if len(pts) <= 12 else 24   # fewer layouts for complex (curved) rooms
cells = ((R.x1 - R.x0) / px + 2) * ((R.y1 - R.y0) / py + 2)
work = cells * (1 if R.is_box else max(4, len(pts) / 4.0))
while STEPS > 12 and work * STEPS * STEPS > 6e6:   # keep big rooms / small tiles responsive
    STEPS -= 4

# ---- 2. measure every layout (cached: sliders for style/anchor only re-score) ----
key = ("datum", tuple((round(x, 1), round(y, 1)) for x, y in pts), tx, ty, g, lim, STEPS)
if sc.sticky.get("datum_key") != key:
    sc.sticky["datum_key"] = key
    sc.sticky["datum_layouts"] = search(R, tx, ty, g, lim, STEPS)
layouts = sc.sticky["datum_layouts"]

anc = (anchor.X, anchor.Y) if anchor is not None else None
mx = float(manual_x) if manual_x is not None else 0.0
my = float(manual_y) if manual_y is not None else 0.0
manual = measure(R, mx % px, my % py, tx, ty, g, lim)  # same layout as the sliders
corner = measure(R, 0.0, 0.0, tx, ty, g, lim)
cox, coy = centre_offset(R, tx, ty, g)
centred = measure(R, cox, coy, tx, ty, g, lim)

pool = layouts + [manual, corner, centred]
t_min, t_max = min(m["tiles"] for m in pool), max(m["tiles"] for m in pool)
c_min, c_max = min(m["cuts"] for m in pool), max(m["cuts"] for m in pool)
s_min = min(m["slivers"] for m in pool)   # slivers this room shape cannot avoid


def rel(value, lo, hi):
    """1 = best possible in this room, 0 = worst possible."""
    return 1.0 if hi == lo else (hi - value) / float(hi - lo)


def score_of(m):
    """Turn the facts about a layout into one score (can go below 0)."""
    efficiency = 0.7 * rel(m["tiles"], t_min, t_max) + 0.3 * rel(m["cuts"], c_min, c_max)
    base = s_w * aesthetic(m, tx, ty) + (1 - s_w) * efficiency
    final = (1 - a_w) * base + a_w * intent(R, m["ox"], m["oy"], tx, ty, g, anc, centre)
    return 100.0 * final - SLIVER_PENALTY * (m["slivers"] - s_min)   # only avoidable slivers cost points


# ---- 3. pick the best, then refine around it in 3 mm steps ----
scores = [score_of(m) for m in layouts]
grid_best = layouts[scores.index(max(scores))]
step_x, step_y = px / STEPS, py / STEPS


def wrap(v, p):
    """Keep an offset inside one pitch (603 mm is the same layout as 0 mm)."""
    v = v % p
    return 0.0 if p - v < 0.01 else v


fine = [measure(R, wrap(grid_best["ox"] + dx, px), wrap(grid_best["oy"] + dy, py), tx, ty, g, lim)
        for dx in frange(-step_x, step_x, 3.0) for dy in frange(-step_y, step_y, 3.0)]
best = max(fine + [grid_best], key=score_of)

chosen = best if use_best else manual
origin = rg.Point3d(R.x0 + chosen["ox"] - px, R.y0 + chosen["oy"] - py, 0)
count_x = int((R.x1 - R.x0) / px) + 2
count_y = int((R.y1 - R.y0) / py) + 2
score = round(max(0.0, score_of(chosen)), 1)

# ---- 4. report ----


def line(name, m):
    return "{:<14}{:>6.1f} | {:>4} | {:>4} | {:>3} | {:>4.0f} mm".format(
        name, max(0.0, score_of(m)), m["tiles"], m["cuts"], m["slivers"], m["min_cut"])


rule = max((corner, centred), key=score_of)
rule_name = "corner start" if rule is corner else "centred start"
lines = ["WARNING: " + w for w in warnings]
lines += [
    "Layouts tested: {} + {} fine (3 mm)".format(len(layouts), len(fine)),
    "{:<14}{:>6} | {:>4} | {:>4} | {:>3} | {}".format("", "score", "stock*", "cuts", "sliv", "smallest cut"),
    line("Corner start", corner),
    line("Centred start", centred),
    line("Manual", manual),
    line("DATUM best", best),
    "Grid shift from room corner: X {:+d} mm, Y {:+d} mm".format(
        int(round(best["ox"] - px if best["ox"] > px / 2 else best["ox"])),
        int(round(best["oy"] - py if best["oy"] > py / 2 else best["oy"]))),
    "vs {}: {:+.1f} pts, {:+d} stock tiles, {:+d} cuts".format(
        rule_name, max(0.0, score_of(best)) - max(0.0, score_of(rule)),
        best["tiles"] - rule["tiles"], best["cuts"] - rule["cuts"]),
] + ([
    "Note: at least {} slivers are unavoidable in this room shape (not penalised).".format(s_min)
] if s_min else []) + [
    "* stock tiles assume no off-cut reuse. Fewer cuts = less cutting labour, not less waste.",
    "Heatmap: green = within 5 pts of best, yellow = within 15, red = 30+ below.",
    "Scores compare layouts in this room only (weights: style {:.2f}, anchor {:.2f}).".format(s_w, a_w),
]
report = "\n".join(lines)
for w in warnings:
    try:
        ghenv.Component.AddRuntimeMessage(
            Grasshopper.Kernel.GH_RuntimeMessageLevel.Warning, w)
    except Exception:
        pass

# ---- 5. heatmap: one square per tested layout, coloured by gap to the best ----
RED, YELLOW, GREEN = (220, 60, 50), (245, 200, 60), (60, 170, 100)
BEST_COL, MANUAL_COL = sd.Color.FromArgb(40, 90, 210), sd.Color.FromArgb(30, 30, 30)


def blend(c1, c2, t):
    t = max(0.0, min(1.0, t))
    return sd.Color.FromArgb(*[int(a + (b - a) * t) for a, b in zip(c1, c2)])


def gap_colour(gap):
    if gap <= 5:
        return sd.Color.FromArgb(*GREEN)
    if gap <= 15:
        return blend(GREEN, YELLOW, (gap - 5) / 10.0)
    return blend(YELLOW, RED, (gap - 15) / 15.0)


top = max(0.0, score_of(best))
W, H = R.x1 - R.x0, R.y1 - R.y0
M = max(W, H)
colw = max(W, 0.6 * M) + 0.15 * M         # width of one column in the side-by-side view
S = min(H, 0.9 * colw)                      # heatmap size
cell = S / STEPS
hx = R.x0 + colw
best_i = int(round(best["ox"] / step_x)) % STEPS
best_j = int(round(best["oy"] / step_y)) % STEPS
man_i = int(round((mx % px) / step_x)) % STEPS
man_j = int(round((my % py) / step_y)) % STEPS

heatmap = rg.Mesh()
for k, s_ in enumerate(scores):
    i, j = divmod(k, STEPS)
    xa, ya = hx + i * cell, R.y0 + j * cell
    v = heatmap.Vertices.Count
    for (ax, ay) in ((xa, ya), (xa + cell, ya), (xa + cell, ya + cell), (xa, ya + cell)):
        heatmap.Vertices.Add(ax, ay, 0)
    heatmap.Faces.AddFace(v, v + 1, v + 2, v + 3)
    if abs(i - best_i) <= 1 and abs(j - best_j) <= 1:
        col = BEST_COL
    elif not use_best and abs(i - man_i) <= 1 and abs(j - man_j) <= 1:
        col = MANUAL_COL
    else:
        col = gap_colour(top - max(0.0, s_))
    for _ in range(4):
        heatmap.VertexColors.Add(col)

# ---- 6. before / after: the best site rule drawn next to the DATUM layout ----
FULL_A, FULL_B = (226, 243, 233), (206, 232, 218)     # two greens = checkerboard
CUT_A, CUT_B = (252, 214, 140), (242, 198, 118)
SLIVER_COL = (220, 50, 50)
INK = (30, 30, 30)


def layout_pieces(room, ox, oy):
    """Every piece of one layout as (polygon, colour) - same rules as measure()."""
    px_, py_ = tx + g, ty + g
    gx = room.x0 + ox - px_
    gy = room.y0 + oy - py_
    nx = int((room.x1 - gx) / px_) + 1
    ny = int((room.y1 - gy) / py_) + 1
    out = []
    for i in range(nx):
        xa = gx + i * px_
        xb = xa + tx
        if xb <= room.x0 or xa >= room.x1:
            continue
        for j in range(ny):
            ya = gy + j * py_
            yb = ya + ty
            if yb <= room.y0 or ya >= room.y1:
                continue
            even = (i + j) % 2 == 0
            if room.cell_fully_inside(xa, ya, xb, yb):
                out.append(([(xa, ya), (xb, ya), (xb, yb), (xa, yb)], FULL_A if even else FULL_B))
                continue
            poly = clip_rect(room.pts, xa, ya, xb, yb)
            if len(poly) < 3:
                continue
            a = poly_area(poly)
            if a < 1.0:
                continue
            if a >= tx * ty - 1.0 * (tx + ty):
                out.append((poly, FULL_A if even else FULL_B))
                continue
            wx = max(p[0] for p in poly) - min(p[0] for p in poly)
            wy = max(p[1] for p in poly) - min(p[1] for p in poly)
            if a / max(wx, wy) < lim:
                out.append((poly, SLIVER_COL))
            else:
                out.append((poly, CUT_A if even else CUT_B))
    return out


def add_poly(mesh, poly, col, dx=0.0, dy=0.0):
    pl = rg.Polyline([rg.Point3d(x + dx, y + dy, 0) for x, y in poly] +
                     [rg.Point3d(poly[0][0] + dx, poly[0][1] + dy, 0)])
    m = rg.Mesh.CreateFromClosedPolyline(pl)
    if m is None:
        return
    m.VertexColors.CreateMonotoneMesh(sd.Color.FromArgb(*col))
    mesh.Append(m)


def add_text(mesh, s, x, y, h):
    """Filled text as a black mesh (no extra components needed)."""
    try:
        ds = Rhino.RhinoDoc.ActiveDoc.DimStyles.Current
        te = rg.TextEntity.Create(s, rg.Plane(rg.Point3d(0, 0, 0), rg.Vector3d.ZAxis), ds, False, 0, 0)
        breps = te.CreateSurfaces(ds, 1.0, 0)
        bb = rg.BoundingBox.Empty
        for b in breps:
            bb.Union(b.GetBoundingBox(True))
        k = h / max(bb.Max.Y - bb.Min.Y, 1e-6)
        xf = rg.Transform.Translation(x, y, 0) * rg.Transform.Scale(rg.Point3d(bb.Min.X, bb.Min.Y, 0), k)
        for b in breps:
            for m in rg.Mesh.CreateFromBrep(b, rg.MeshingParameters.FastRenderMesh) or []:
                m.Transform(xf)
                m.VertexColors.CreateMonotoneMesh(sd.Color.FromArgb(*INK))
                mesh.Append(m)
    except Exception:
        pass


compare = rg.Mesh()
txt = min(0.035 * M, 0.95 * colw / 21.5)  # labels never wider than their column
shift = -colw                            # "before" copy sits one column to the left
rule_ox, rule_oy = rule["ox"], rule["oy"]
for poly, col in layout_pieces(R, rule_ox, rule_oy):
    add_poly(compare, poly, col, shift, 0.0)


def summary(m):
    return "{} tiles, {} cuts, {} slivers".format(m["tiles"], m["cuts"], m["slivers"])


label_y = R.y1 + 0.8 * txt            # stats line; title line sits above it
title_y = label_y + 1.8 * txt
add_text(compare, "BEFORE: site rule ({})".format(rule_name), R.x0 + shift, title_y, 1.3 * txt)
add_text(compare, summary(rule), R.x0 + shift, label_y, txt)
add_text(compare, "AFTER: DATUM" if use_best else "MANUAL LAYOUT", R.x0, title_y, 1.3 * txt)
add_text(compare, summary(chosen), R.x0, label_y, txt)
add_text(compare, "HEATMAP: {} start positions".format(len(layouts)), hx, title_y, 1.3 * txt)
add_text(compare, "blue = best, green = close, red = poor", hx, label_y, txt)

# ---- 7. the tiles themselves (replaces the old Tile Grid + Tile Sorter) ----
TILE_FULL, TILE_CUT, TILE_SLIVER = (170, 210, 185), (245, 170, 80), (220, 50, 50)
preview, colours = [], []
n_full = n_cut = n_sliver = 0
for poly, col in layout_pieces(R, chosen["ox"], chosen["oy"]):
    crv = rg.PolylineCurve([rg.Point3d(x, y, 0) for x, y in poly] + [rg.Point3d(poly[0][0], poly[0][1], 0)])
    if col == SLIVER_COL:
        c = TILE_SLIVER
        n_sliver += 1
    elif col in (FULL_A, FULL_B):
        c = TILE_FULL
        n_full += 1
    else:
        c = TILE_CUT
        n_cut += 1
    srf = rg.Brep.CreatePlanarBreps(crv, 0.01)
    if srf:
        preview.append(srf[0])
        colours.append(sd.Color.FromArgb(*c))
