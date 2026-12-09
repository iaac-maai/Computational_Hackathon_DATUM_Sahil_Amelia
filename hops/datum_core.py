"""DATUM core - the tile setout solver, independent of Rhino/Grasshopper.

Same maths as the Grasshopper script (datum.py), made faster:
  * each column strip of the room is clipped ONCE per X offset and reused for
    every Y offset (the old script re-clipped the whole outline for every tile);
  * the search is split across all CPU cores;
  * results are cached, so Style / Anchor changes only re-score.

Used by datum_hops.py (the Hops server). Plain Python 3, no extra packages.
"""
import math
import os
from concurrent.futures import ProcessPoolExecutor

SLIVER_PENALTY = 15  # points lost for every avoidable sliver (design heuristic)


# ---------------------------------------------------------------- geometry
def poly_area(pts):
    a = 0.0
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        a += x1 * y2 - x2 * y1
    return abs(a) / 2.0


def _clip(pts, inside, cross):
    out = []
    if not pts:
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


def _xc(xv):
    def f(p, q):
        t = (xv - p[0]) / (q[0] - p[0])
        return (xv, p[1] + t * (q[1] - p[1]))
    return f


def _yc(yv):
    def f(p, q):
        t = (yv - p[1]) / (q[1] - p[1])
        return (p[0] + t * (q[0] - p[0]), yv)
    return f


def clip_x(poly, xmin, xmax):
    pts = _clip(poly, lambda p: p[0] >= xmin, _xc(xmin))
    return _clip(pts, lambda p: p[0] <= xmax, _xc(xmax))


def clip_y(poly, ymin, ymax):
    pts = _clip(poly, lambda p: p[1] >= ymin, _yc(ymin))
    return _clip(pts, lambda p: p[1] <= ymax, _yc(ymax))


def clip_rect(poly, xmin, ymin, xmax, ymax):
    return clip_y(clip_x(poly, xmin, xmax), ymin, ymax)


def simplify(pts, tol=0.01):
    """Drop repeated and collinear points (a sampled rectangle becomes 4 corners)."""
    out = []
    for p in pts:
        if not out or abs(p[0] - out[-1][0]) > 1e-6 or abs(p[1] - out[-1][1]) > 1e-6:
            out.append(p)
    if len(out) > 1 and abs(out[0][0] - out[-1][0]) < 1e-6 and abs(out[0][1] - out[-1][1]) < 1e-6:
        out.pop()
    changed = True
    while changed and len(out) > 3:
        changed = False
        n = len(out)
        for i in range(n):
            a, b, c = out[i - 1], out[i], out[(i + 1) % n]
            cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if abs(cross) <= tol * math.hypot(c[0] - a[0], c[1] - a[1]):
                out.pop(i)
                changed = True
                break
    return out


def crosses_itself(poly):
    def ccw(a, b, c):
        return (c[1] - a[1]) * (b[0] - a[0]) - (b[1] - a[1]) * (c[0] - a[0])
    n = len(poly)
    if n > 400:
        return False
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
    def __init__(self, pts):
        self.pts = pts
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        self.x0, self.x1, self.y0, self.y1 = min(xs), max(xs), min(ys), max(ys)
        self.area = poly_area(pts)
        self.edges = [(pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))]


# ---------------------------------------------------------------- measuring
def _piece(poly, tx, ty, lim):
    """Classify one clipped piece: None (speck), 'full', 'sliver' or 'cut' + sizes."""
    if len(poly) < 3:
        return None
    a = poly_area(poly)
    if a < 1.0:
        return None
    if a >= tx * ty - 1.0 * (tx + ty):
        return ("full", 0, 0, 0)
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    wx, wy = max(xs) - min(xs), max(ys) - min(ys)
    usable = a / max(wx, wy)
    return ("sliver" if usable < lim else "cut", wx, wy, usable)


def _strips(pts, room_x0, room_x1, ox, tx, px):
    """Room clipped to every tile column for one X offset: [(column_index, strip, ymin, ymax)]."""
    gx = room_x0 + ox - px
    nx = int((room_x1 - gx) / px) + 1
    out = []
    for i in range(nx):
        xa = gx + i * px
        xb = xa + tx
        if xb <= room_x0 or xa >= room_x1:
            continue
        s = clip_x(pts, xa, xb)
        if len(s) >= 3:
            sy0, sy1 = min(p[1] for p in s), max(p[1] for p in s)
            sx0, sx1 = min(p[0] for p in s), max(p[0] for p in s)
            box = abs(poly_area(s) - (sx1 - sx0) * (sy1 - sy0)) < 1e-3 * (sx1 - sx0 + sy1 - sy0)
            out.append((i, s, sy0, sy1, box))
    return out


def _measure_with_strips(strips, room_y0, room_y1, ox, oy, tx, ty, py, lim):
    gy = room_y0 + oy - py
    ny = int((room_y1 - gy) / py) + 1
    pieces = full = slivers = 0
    min_cut = min(tx, ty)
    x_cuts, y_cuts = [], []
    for _, s, sy0, sy1, box in strips:
        s_full = box and (max(p[0] for p in s) - min(p[0] for p in s)) >= tx - 1e-9
        j0 = max(0, int((sy0 - gy - ty) / py))
        for j in range(j0, ny):
            ya = gy + j * py
            yb = ya + ty
            if yb <= room_y0 or ya >= room_y1 or yb <= sy0:
                continue
            if ya >= sy1:
                break
            if box and ya >= sy0 and yb <= sy1 and s_full:   # whole tile inside a rectangular strip
                pieces += 1
                full += 1
                continue
            r = _piece(clip_y(s, ya, yb), tx, ty, lim)
            if r is None:
                continue
            pieces += 1
            kind, wx, wy, usable = r
            if kind == "full":
                full += 1
                continue
            min_cut = min(min_cut, usable)
            if kind == "sliver":
                slivers += 1
            if wx < tx - 1:
                x_cuts.append(wx)
            if wy < ty - 1:
                y_cuts.append(wy)
    return {"ox": ox, "oy": oy, "tiles": pieces, "cuts": pieces - full,
            "slivers": slivers, "min_cut": min_cut, "x_cuts": x_cuts, "y_cuts": y_cuts}


def _column_job(args):
    """Worker: all Y offsets for one X offset (strips are clipped once, reused)."""
    pts, bounds, ox, oys, tx, ty, g, lim = args
    x0, x1, y0, y1 = bounds
    px, py = tx + g, ty + g
    strips = _strips(pts, x0, x1, ox, tx, px)
    return [_measure_with_strips(strips, y0, y1, ox, oy, tx, ty, py, lim) for oy in oys]


def measure(room, ox, oy, tx, ty, g, lim):
    return _column_job((room.pts, (room.x0, room.x1, room.y0, room.y1), ox, [oy], tx, ty, g, lim))[0]


_POOL = None


def _pool():
    global _POOL
    if _POOL is None:
        _POOL = ProcessPoolExecutor(max_workers=max(1, (os.cpu_count() or 2) - 1))
    return _POOL


def measure_grid(room, oxs, oys, tx, ty, g, lim, parallel=True):
    jobs = [(room.pts, (room.x0, room.x1, room.y0, room.y1), ox, oys, tx, ty, g, lim) for ox in oxs]
    if parallel and len(jobs) > 4:
        cols = list(_pool().map(_column_job, jobs, chunksize=max(1, len(jobs) // 16)))
    else:
        cols = [_column_job(j) for j in jobs]
    return [m for col in cols for m in col]


# ---------------------------------------------------------------- scoring
def uniformity(cuts, tile):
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


def centre_offset(room, tx, ty, g):
    px, py = tx + g, ty + g
    cx = (room.x0 + room.x1) / 2.0
    cy = (room.y0 + room.y1) / 2.0
    return (cx - tx / 2.0 - room.x0 + px) % px, (cy - ty / 2.0 - room.y0 + py) % py


def frange(lo, hi, step):
    out, v = [], lo
    while v <= hi + 1e-9:
        out.append(v)
        v += step
    return out


def wrap(v, p):
    v = v % p
    return 0.0 if p - v < 0.01 else v


# ---------------------------------------------------------------- solver
_CACHE = {}


def solve(pts, tx, ty, g, lim, style=0.5, anchor_w=0.0, anchor=None, centre=True,
          manual_x=0.0, manual_y=0.0, use_best=True, parallel=True):
    """Everything the Grasshopper component used to compute, as plain data."""
    pts = simplify(pts)
    R = Room(pts)
    px, py = tx + g, ty + g
    warnings = []
    if crosses_itself(pts):
        warnings.append("Room outline crosses itself - results are not reliable.")
    if lim >= min(tx, ty):
        warnings.append("Sliver Limit is as big as the tile - every cut counts as a sliver.")
    longest = max(R.edges, key=lambda e: math.hypot(e[1][0] - e[0][0], e[1][1] - e[0][1]))
    ang = math.degrees(math.atan2(longest[1][1] - longest[0][1], longest[1][0] - longest[0][0])) % 90
    if len(pts) <= 12 and 1.0 < ang < 89.0:
        warnings.append("Main walls are not aligned to X/Y - the grid stays world-aligned.")

    steps = 40
    key = (tuple((round(x, 1), round(y, 1)) for x, y in pts), tx, ty, g, lim, steps)
    if key not in _CACHE:
        oxs = [px * i / steps for i in range(steps)]
        oys = [py * j / steps for j in range(steps)]
        _CACHE.clear()
        _CACHE[key] = measure_grid(R, oxs, oys, tx, ty, g, lim, parallel)
    layouts = _CACHE[key]

    manual = measure(R, manual_x % px, manual_y % py, tx, ty, g, lim)
    corner = measure(R, 0.0, 0.0, tx, ty, g, lim)
    cox, coy = centre_offset(R, tx, ty, g)
    centred = measure(R, cox, coy, tx, ty, g, lim)
    pool = layouts + [manual, corner, centred]
    t_min, t_max = min(m["tiles"] for m in pool), max(m["tiles"] for m in pool)
    c_min, c_max = min(m["cuts"] for m in pool), max(m["cuts"] for m in pool)
    s_min = min(m["slivers"] for m in pool)

    def rel(v, lo, hi):
        return 1.0 if hi == lo else (hi - v) / float(hi - lo)

    def score_of(m):
        eff = 0.7 * rel(m["tiles"], t_min, t_max) + 0.3 * rel(m["cuts"], c_min, c_max)
        base = style * aesthetic(m, tx, ty) + (1 - style) * eff
        final = (1 - anchor_w) * base + anchor_w * intent(R, m["ox"], m["oy"], tx, ty, g, anchor, centre)
        return 100.0 * final - SLIVER_PENALTY * (m["slivers"] - s_min)

    scores = [score_of(m) for m in layouts]
    grid_best = layouts[scores.index(max(scores))]
    sx, sy = px / steps, py / steps
    fox = sorted(set(wrap(grid_best["ox"] + d, px) for d in frange(-sx, sx, 3.0)))
    foy = sorted(set(wrap(grid_best["oy"] + d, py) for d in frange(-sy, sy, 3.0)))
    fine = measure_grid(R, fox, foy, tx, ty, g, lim, parallel)
    best = max(fine + [grid_best], key=score_of)
    chosen = best if use_best else manual
    rule = max((corner, centred), key=score_of)

    return {"room": R, "tx": tx, "ty": ty, "g": g, "lim": lim, "steps": steps,
            "layouts": layouts, "scores": scores, "score_of": score_of,
            "best": best, "chosen": chosen, "manual": manual, "corner": corner,
            "centred": centred, "rule": rule,
            "rule_name": "corner start" if rule is corner else "centred start",
            "n_fine": len(fine), "s_min": s_min, "warnings": warnings,
            "style": style, "anchor_w": anchor_w, "use_best": use_best}


# ---------------------------------------------------------------- drawing data
FULL, CUT, SLIVER = "full", "cut", "sliver"


def layout_pieces(R, ox, oy, tx, ty, g, lim):
    """Every piece of one layout: (polygon, kind, checker) with kind full/cut/sliver."""
    px, py = tx + g, ty + g
    out = []
    for i, s, sy0, sy1, _ in _strips(R.pts, R.x0, R.x1, ox, tx, px):
        gy = R.y0 + oy - py
        ny = int((R.y1 - gy) / py) + 1
        for j in range(ny):
            ya = gy + j * py
            yb = ya + ty
            if yb <= sy0 or ya >= sy1:
                continue
            poly = clip_y(s, ya, yb)
            r = _piece(poly, tx, ty, lim)
            if r is None:
                continue
            out.append((poly, r[0], (i + j) % 2 == 0))
    return out


def gap_colour(gap):
    RED, YELLOW, GREEN = (220, 60, 50), (245, 200, 60), (60, 170, 100)

    def blend(c1, c2, t):
        t = max(0.0, min(1.0, t))
        return tuple(int(a + (b - a) * t) for a, b in zip(c1, c2))
    if gap <= 5:
        return GREEN
    if gap <= 15:
        return blend(GREEN, YELLOW, (gap - 5) / 10.0)
    return blend(YELLOW, RED, (gap - 15) / 15.0)


BEST_COL = (40, 90, 210)


def rel_colour(t):
    """0 = worst start in this room (red) -> yellow -> green = near the best."""
    RED, YELLOW, GREEN = (220, 60, 50), (245, 200, 60), (60, 170, 100)
    if t >= 0.6:
        a, b, u = YELLOW, GREEN, (t - 0.6) / 0.4
    else:
        a, b, u = RED, YELLOW, t / 0.6
    return tuple(int(p + (q - p) * u) for p, q in zip(a, b))


def room_heatmap(res, cells_long=60, levels=8):
    """Heatmap drawn in the ROOM'S OWN SHAPE.

    A start position = where a tile corner sits, and it repeats every tile + grout.
    So every point of the floor gets the score of putting a tile corner there.
    Cells of equal colour along a row are merged to keep the geometry light.
    Returns [(polygon, (r, g, b))] plus the best layout's tile corners inside the room.
    """
    R, tx, ty, g, steps = res["room"], res["tx"], res["ty"], res["g"], res["steps"]
    px, py = tx + g, ty + g
    sc = res["scores"]
    top = max(0.0, res["score_of"](res["best"]))
    W, H = R.x1 - R.x0, R.y1 - R.y0
    d = max(W, H) / float(cells_long)
    nx, ny = int(math.ceil(W / d)), int(math.ceil(H / d))

    lo = min(sc)
    span = max(1e-6, max(sc) - lo)
    sub = max(1, int(math.ceil(d / (min(px, py) / steps))))   # samples per cell edge

    def colour_at(x, y):
        """Best start inside this cell, on a relative scale: 0 = worst in room, 1 = best."""
        v = lo
        for a in range(sub):
            for b in range(sub):
                xx = x - d / 2 + (a + 0.5) * d / sub
                yy = y - d / 2 + (b + 0.5) * d / sub
                i = int(round(((xx - R.x0) % px) / (px / steps))) % steps
                j = int(round(((yy - R.y0) % py) / (py / steps))) % steps
                v = max(v, sc[i * steps + j])
        t = round((v - lo) / span * levels) / float(levels)   # quantise so runs merge
        return rel_colour(t)

    # best layout's tile corners (first-tile positions that give the best result)
    b = res["best"]
    corners = []
    cx0 = R.x0 + b["ox"] - px
    cy0 = R.y0 + b["oy"] - py
    for a in range(int(W / px) + 3):
        for c in range(int(H / py) + 3):
            x, y = cx0 + a * px, cy0 + c * py
            if R.x0 <= x <= R.x1 and R.y0 <= y <= R.y1 and _inside(x, y, R.pts):
                corners.append((x, y))
    best_cells = set((int((x - R.x0) / d), int((y - R.y0) / d)) for x, y in corners)

    out = []
    for r in range(ny):
        ya, yb = R.y0 + r * d, min(R.y1, R.y0 + (r + 1) * d)
        row = clip_y(R.pts, ya, yb)
        if len(row) < 3:
            continue
        c = 0
        while c < nx:
            col = BEST_COL if (c, r) in best_cells else colour_at(R.x0 + (c + 0.5) * d, ya + 0.5 * d)
            c2 = c + 1
            while c2 < nx and (c2, r) not in best_cells and col != BEST_COL and \
                    colour_at(R.x0 + (c2 + 0.5) * d, ya + 0.5 * d) == col:
                c2 += 1
            poly = clip_x(row, R.x0 + c * d, min(R.x1, R.x0 + c2 * d))
            if len(poly) >= 3 and poly_area(poly) > 1.0:
                out.append((poly, col))
            c = c2
    return out, corners


def _inside(x, y, poly):
    inside = False
    j = len(poly) - 1
    for i in range(len(poly)):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def report(res):
    so = res["score_of"]

    def line(name, m):
        return "{:<14}{:>6.1f} | {:>4} | {:>4} | {:>3} | {:>4.0f} mm".format(
            name, max(0.0, so(m)), m["tiles"], m["cuts"], m["slivers"], m["min_cut"])
    b, rule = res["best"], res["rule"]
    px, py = res["tx"] + res["g"], res["ty"] + res["g"]
    lines = ["WARNING: " + w for w in res["warnings"]] + [
        "Layouts tested: {} + {} fine (3 mm)  [Hops server]".format(len(res["layouts"]), res["n_fine"]),
        "{:<14}{:>6} | {:>4} | {:>4} | {:>3} | {}".format("", "score", "stock", "cuts", "sliv", "smallest cut"),
        line("Corner start", res["corner"]), line("Centred start", res["centred"]),
        line("Manual", res["manual"]), line("DATUM best", b),
        "Grid shift from room corner: X {:+d} mm, Y {:+d} mm".format(
            int(round(b["ox"] - px if b["ox"] > px / 2 else b["ox"])),
            int(round(b["oy"] - py if b["oy"] > py / 2 else b["oy"]))),
        "vs {}: {:+.1f} pts, {:+d} stock tiles, {:+d} cuts".format(
            res["rule_name"], max(0.0, so(b)) - max(0.0, so(rule)),
            b["tiles"] - rule["tiles"], b["cuts"] - rule["cuts"]),
    ]
    if res["s_min"]:
        lines.append("Note: at least {} slivers are unavoidable in this room shape.".format(res["s_min"]))
    if res.get("other") is not None:
        o = res["other"]
        gx_, gy_ = res.get("given", (res["tx"], res["ty"]))
        if res.get("rotated"):
            lines.append("ORIENTATION: tile turned 90 deg ({:.0f} x {:.0f}) - {} slivers vs {} as drawn.".format(
                res["tx"], res["ty"], b["slivers"], o["slivers"]))
        else:
            lines.append("ORIENTATION: tile as drawn ({:.0f} x {:.0f}) is better - {} slivers vs {} turned.".format(
                gx_, gy_, b["slivers"], o["slivers"]))
    sx, sy = _start_point(res, b)
    lines.append("START HERE: first full tile corner {:.0f} mm from the left-most wall, "
                 "{:.0f} mm from the bottom-most wall.".format(sx - res["room"].x0, sy - res["room"].y0))
    _, cs = cut_list(res)
    lines.append("ORDER: {} tiles incl. {:.0f}% spare ({:.2f} m2) | {} full, {} cut, {} slivers | waste {:.1f}%".format(
        cs["order"], 100 * cs["spare"], cs["order_m2"], cs["full"], cs["cut"], cs["sliver"], 100 * cs["waste"]))
    lines.append("Start map: colour = slivers if the first tile starts on that spot "
                 "(green = fewest, amber = 1-2 more, red = 3+ more). Repeats every tile.")
    return "\n".join(lines)


# ---------------------------------------------------------------- simple heatmap (one tile)
GREEN_C, AMBER_C, RED_C = (60, 170, 100), (245, 190, 60), (220, 60, 50)
BEST_C, MANUAL_C, FRAME_C = (40, 90, 210), (30, 30, 30), (40, 40, 40)


def cross(x, y, colr, size, z=2.0):
    w, l = size / 9.0, size
    return [([(x - l, y - w), (x + l, y - w), (x + l, y + w), (x - l, y + w)], colr, z),
            ([(x - w, y - l), (x + w, y - l), (x + w, y + l), (x - w, y + l)], colr, z)]


def tile_heatmap(res, hx, hy, S):
    """The whole search drawn as ONE tile, enlarged to an S x S square at (hx, hy).

    Every start position = where the first tile's corner goes, and all of them fit
    inside one tile (+ grout). Colour = slivers if you start there:
    green = fewest possible, amber = 1-2 more, red = 3+ more.
    Returns (pieces, info): pieces = [(polygon, colour, z)].
    """
    tx, ty, g, steps = res["tx"], res["ty"], res["g"], res["steps"]
    px, py = tx + g, ty + g
    lays = res["layouts"]
    s_lo = min(m["slivers"] for m in lays)
    Sx, Sy = (S, S * py / px) if px >= py else (S * px / py, S)

    def col(m):
        d = m["slivers"] - s_lo
        return GREEN_C if d == 0 else (AMBER_C if d <= 2 else RED_C)

    pieces = []
    cw, ch = Sx / steps, Sy / steps
    for j in range(steps):
        i = 0
        while i < steps:
            c = col(lays[i * steps + j])
            i2 = i + 1
            while i2 < steps and col(lays[i2 * steps + j]) == c:
                i2 += 1
            pieces.append(([(hx + i * cw, hy + j * ch), (hx + i2 * cw, hy + j * ch),
                            (hx + i2 * cw, hy + (j + 1) * ch), (hx + i * cw, hy + (j + 1) * ch)], c, 1.0))
            i = i2
    f = S / 150.0
    for poly in ([(hx, hy - f), (hx + Sx, hy - f), (hx + Sx, hy), (hx, hy)],
                 [(hx, hy + Sy), (hx + Sx, hy + Sy), (hx + Sx, hy + Sy + f), (hx, hy + Sy + f)],
                 [(hx - f, hy - f), (hx, hy - f), (hx, hy + Sy + f), (hx - f, hy + Sy + f)],
                 [(hx + Sx, hy - f), (hx + Sx + f, hy - f), (hx + Sx + f, hy + Sy + f), (hx + Sx, hy + Sy + f)]):
        pieces.append((poly, FRAME_C, 1.5))
    b, man = res["best"], res["manual"]
    pieces += cross(hx + b["ox"] / px * Sx, hy + b["oy"] / py * Sy, BEST_C, S / 14.0)
    if not res["use_best"]:
        r = S / 40.0
        mx, my = hx + man["ox"] / px * Sx, hy + man["oy"] / py * Sy
        pieces.append(([(mx - r, my - r), (mx + r, my - r), (mx + r, my + r), (mx - r, my + r)], MANUAL_C, 2.5))
    return pieces, {"s_lo": s_lo, "size": (Sx, Sy)}


def first_tile_marker(res, size):
    """Cross on the floor plan at the chosen layout's start point (first full tile, bottom-left)."""
    x, y = _start_point(res, res["chosen"])
    return cross(x, y, BEST_C if res["use_best"] else MANUAL_C, size, 3.0), (x, y)


# ---------------------------------------------------------------- start map (room shape, 3 colours)
def _start_point(res, m):
    """Corner of the first FULL tile nearest the room's bottom-left: a usable site start point."""
    R, tx, ty, g = res["room"], res["tx"], res["ty"], res["g"]
    px, py = tx + g, ty + g
    x0, y0 = R.x0 + m["ox"] - px, R.y0 + m["oy"] - py
    best = None
    for a in range(int((R.x1 - R.x0) / px) + 3):
        for b in range(int((R.y1 - R.y0) / py) + 3):
            x, y = x0 + a * px, y0 + b * py
            if all(_inside(cx, cy, R.pts) for cx, cy in ((x + 1, y + 1), (x + tx - 1, y + 1),
                                                           (x + tx - 1, y + ty - 1), (x + 1, y + ty - 1))):
                d = (x - R.x0) + (y - R.y0)
                if best is None or d < best[0]:
                    best = (d, x, y)
    if best is None:
        return x0 + px, y0 + py
    return best[1], best[2]


def start_map(res, dx, cells_long=64):
    """Room-shaped map: colour of a spot = slivers if the first tile starts there.

    green = fewest slivers possible, amber = 1-2 more, red = 3+ more.
    Starting one tile further along gives the same layout, so the pattern repeats every tile.
    Returns (pieces, info) with pieces = [(polygon, colour, z)], already shifted by dx.
    """
    R, tx, ty, g, steps = res["room"], res["tx"], res["ty"], res["g"], res["steps"]
    px, py = tx + g, ty + g
    lays = res["layouts"]
    s_lo = min([m["slivers"] for m in lays] + [res["best"]["slivers"]])
    W, H = R.x1 - R.x0, R.y1 - R.y0
    d = max(W, H) / float(cells_long)
    nx, ny = int(math.ceil(W / d)), int(math.ceil(H / d))

    sub = max(1, int(math.ceil(d / (min(px, py) / steps))))

    def colour_at(x, y):
        """Best (fewest-sliver) start anywhere inside this cell."""
        k = None
        for a in range(sub):
            for b in range(sub):
                xx = x - d / 2 + (a + 0.5) * d / sub
                yy = y - d / 2 + (b + 0.5) * d / sub
                i = int(round(((xx - R.x0) % px) / (px / steps))) % steps
                j = int(round(((yy - R.y0) % py) / (py / steps))) % steps
                v = lays[i * steps + j]["slivers"]
                k = v if k is None else min(k, v)
        k -= s_lo
        return GREEN_C if k <= 0 else (AMBER_C if k <= 2 else RED_C)

    pieces = []
    for r in range(ny):
        ya, yb = R.y0 + r * d, min(R.y1, R.y0 + (r + 1) * d)
        row = clip_y(R.pts, ya, yb)
        if len(row) < 3:
            continue
        c = 0
        while c < nx:
            col = colour_at(R.x0 + (c + 0.5) * d, ya + 0.5 * d)
            c2 = c + 1
            while c2 < nx and colour_at(R.x0 + (c2 + 0.5) * d, ya + 0.5 * d) == col:
                c2 += 1
            poly = clip_x(row, R.x0 + c * d, min(R.x1, R.x0 + c2 * d))
            if len(poly) >= 3 and poly_area(poly) > 1.0:
                pieces.append(([(x + dx, y) for x, y in poly], col, 1.0))
            c = c2
    size = max(W, H) / 30.0
    bx, by = _start_point(res, res["best"])
    pieces += [([(x + dx, y) for x, y in p], c_, 2.0) for p, c_, _ in cross(bx, by, BEST_C, size)]
    info = {"s_lo": s_lo, "best": (bx, by), "from_left": bx - R.x0, "from_bottom": by - R.y0}
    if not res["use_best"]:
        mx, my = _start_point(res, res["manual"])
        r = size / 2.5
        pieces.append(([(mx - r + dx, my - r), (mx + r + dx, my - r), (mx + r + dx, my + r),
                        (mx - r + dx, my + r)], MANUAL_C, 2.5))
        info["manual"] = (mx, my)
    return pieces, info


# ---------------------------------------------------------------- feature 1: try both orientations
def solve_auto(pts, tx, ty, g, lim, rotate=True, **kw):
    """Solve with the tile as given and, if rotate and the tile is not square, turned 90 degrees.

    The better one wins: fewer slivers first, then the higher score.
    The BEFORE (site rule) always uses the tile as given - that is what site would do.
    """
    a = solve(pts, tx, ty, g, lim, **kw)
    a["rotated"], a["given"] = False, (tx, ty)
    a["rule_dims"] = (tx, ty)
    if not rotate or abs(tx - ty) < 0.5 or not kw.get("use_best", True):
        a["other"] = None
        return a
    b = solve(pts, ty, tx, g, lim, **kw)
    ka = (a["best"]["slivers"], -a["score_of"](a["best"]))
    kb = (b["best"]["slivers"], -b["score_of"](b["best"]))
    if kb < ka:
        b["rotated"], b["given"], b["other"] = True, (tx, ty), a["best"]
        b["rule"], b["rule_name"], b["rule_dims"] = a["rule"], a["rule_name"], (tx, ty)
        b["rule_score"] = a["score_of"](a["rule"])
        return b
    a["other"] = b["best"]
    return a


# ---------------------------------------------------------------- feature 2: cut list
def cut_list(res, spare=0.10, round_to=5):
    """Site cut list for the chosen layout: what to cut, how many, what to order."""
    R, tx, ty, g, lim = res["room"], res["tx"], res["ty"], res["g"], res["lim"]
    m = res["chosen"]
    groups = {}
    full = 0
    used_area = 0.0
    for poly, kind, _ in layout_pieces(R, m["ox"], m["oy"], tx, ty, g, lim):
        a = poly_area(poly)
        used_area += a
        if kind == "full":
            full += 1
            continue
        xs = [p[0] for p in poly]
        ys = [p[1] for p in poly]
        wx, wy = max(xs) - min(xs), max(ys) - min(ys)
        rw = int(round(wx / round_to) * round_to)
        rh = int(round(wy / round_to) * round_to)
        shaped = a < 0.97 * wx * wy
        if shaped:
            what = "shaped cut (curved wall), fits {} x {} mm".format(rw, rh)
        elif wx < tx - 1 and wy < ty - 1:
            what = "corner cut {} x {} mm".format(rw, rh)
        elif wx < tx - 1:
            what = "cut to {} mm wide".format(rw)
        else:
            what = "cut to {} mm long".format(rh)
        key = (kind, what)
        groups[key] = groups.get(key, 0) + 1
    stock = full + sum(groups.values())
    tile_m2 = tx * ty / 1e6
    order = int(math.ceil(stock * (1 + spare)))
    waste = 1.0 - (R.area / 1e6) / max(1e-9, stock * tile_m2)
    rows = [("full tile {} x {} mm".format(int(tx), int(ty)), full, "")]
    for (kind, what), n in sorted(groups.items(), key=lambda kv: (kv[0][0] != "sliver", -kv[1], kv[0][1])):
        rows.append((what, n, "SLIVER - narrower than {} mm".format(int(lim)) if kind == "sliver" else ""))
    summary = {"full": full, "cut": sum(n for (k, _), n in groups.items() if k == "cut"),
               "sliver": sum(n for (k, _), n in groups.items() if k == "sliver"),
               "stock": stock, "order": order, "order_m2": order * tile_m2,
               "floor_m2": R.area / 1e6, "waste": waste, "spare": spare}
    return rows, summary


def cut_list_csv(res):
    rows, s = cut_list(res)
    tx, ty = res["tx"], res["ty"]
    out = ["DATUM cut list",
           "Tile,{} x {} mm{}".format(int(tx), int(ty), " (turned 90 degrees)" if res.get("rotated") else ""),
           "Grout,{} mm".format(res["g"]),
           "",
           "Piece,Count,Note"]
    out += ['"{}",{},{}'.format(w, n, note) for w, n, note in rows]
    out += ["",
            "Floor area,{:.2f} m2".format(s["floor_m2"]),
            "Tiles used (no off-cut reuse),{}".format(s["stock"]),
            "Waste,{:.1f} %".format(100 * s["waste"]),
            "ORDER (incl. {:.0f} % spare),{} tiles = {:.2f} m2".format(100 * s["spare"], s["order"], s["order_m2"])]
    return "\n".join(out)
