#!/usr/bin/env python3
import csv
import gzip
import json
from collections import Counter, defaultdict, deque
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(__file__).resolve().parent.parent / "data"  # Rebrickable bulk CSVs (see README)
OUT_DIR.mkdir(parents=True, exist_ok=True)

# Authentic 16x12 standing 8-bit Mario sprite (top row = 0, bottom row = 15)
# R = Red (4), L = Blue (1), B = Reddish Brown (70), T = Tan (19), Y = Yellow (14), K = Black (0), . = empty
SPRITE = [
    "...RRRRR....",  # 0  cap top
    "..RRRRRRRRR.",  # 1  cap brim
    "..BBBTTKT...",  # 2  hair, forehead, eye
    ".BTBTTTKTTT.",  # 3  hair, ear, sideburn, eye, nose top
    ".BTBBTTTBTTT",  # 4  hair, ear, sideburn, cheek, mustache corner, nose tip
    ".BBTTTTBBBB.",  # 5  back hair, cheek, mustache
    "...TTTTTTT..",  # 6  chin / neck
    "..RRLRRR....",  # 7  shoulders & left strap
    ".RRRLRRLRRR.",  # 8  shirt & both straps
    "RRRRLLLLRRRR",  # 9  arms & overall bib
    "TTRLYLLYLRTT",  # 10 hands, sleeves, overalls & yellow buttons
    "TTTLLLLLLTTT",  # 11 hands & overalls
    "TTLLLLLLLLTT",  # 12 hands & waist
    "..LLL..LLL..",  # 13 legs (2-pixel gap)
    ".BBB....BBB.",  # 14 boots top
    "BBBB....BBBB",  # 15 boots sole
]

assert len(SPRITE) == 16
assert all(len(r) == 12 for r in SPRITE)

COLOR_MAP = {
    "R": (4, "Red", "#C91A09"),
    "L": (1, "Blue", "#0055BF"),
    "B": (70, "Reddish Brown", "#582A12"),
    "T": (19, "Tan", "#E4CD9E"),
    "Y": (14, "Yellow", "#F2CD37"),
    "K": (0, "Black", "#05131D"),
}

# Scale: 5 studs wide x 4 bricks tall per pixel, 4 studs deep
PX_W = 5
PX_H = 4
DEPTH = 4
TOTAL_W = 12 * PX_W  # 60 studs = 480 mm = 18.90 in
TOTAL_H = 16 * PX_H  # 64 bricks = 614.4 mm = 24.19 in (2.02 ft)

PART_NAMES = {
    "3001": "Brick 2 x 4",
    "3002": "Brick 2 x 3",
    "3003": "Brick 2 x 2",
    "3010": "Brick 1 x 4",
    "3622": "Brick 1 x 3",
    "3004": "Brick 1 x 2",
    "3005": "Brick 1 x 1",
}

def pack_horizontal_run_dy2(x0, length, y0, z, ch, stagger_mode):
    """Pack a horizontal run of width length and depth 2 along x with 2x4, 2x3, 2x2, 1x2(rot)."""
    bricks = []
    pos = x0
    rem = length
    if stagger_mode == 1 and rem >= 5:
        first = 2
        bricks.append((pos, y0, z, first, 2, ch))
        pos += first
        rem -= first
    elif stagger_mode == 2 and rem >= 6:
        first = 3
        bricks.append((pos, y0, z, first, 2, ch))
        pos += first
        rem -= first

    while rem > 0:
        if rem >= 4 and rem != 5:
            w = 4
        elif rem == 5:
            w = 3  # 3 + 2
        elif rem == 3:
            w = 3
        elif rem == 2:
            w = 2
        else:
            w = 1  # dx=1, dy=2 -> Brick 1x2 rotated
        bricks.append((pos, y0, z, w, 2, ch))
        pos += w
        rem -= w
    return bricks

def pack_transverse_run_dy4(x0, length, z, ch, odd_shift):
    """Pack a run of width length and full depth 4 using transverse 2x4 (dx=2,dy=4) and 1x4 (dx=1,dy=4)."""
    bricks = []
    pos = x0
    rem = length
    if odd_shift and rem % 2 == 1:
        bricks.append((pos, 0, z, 1, 4, ch))
        pos += 1
        rem -= 1
    while rem >= 2:
        bricks.append((pos, 0, z, 2, 4, ch))
        pos += 2
        rem -= 2
    if rem == 1:
        bricks.append((pos, 0, z, 1, 4, ch))
    return bricks

def brick_part_num(dx, dy):
    a, b = sorted((dx, dy))
    return {
        (2, 4): "3001",
        (2, 3): "3002",
        (2, 2): "3003",
        (1, 4): "3010",
        (1, 3): "3622",
        (1, 2): "3004",
        (1, 1): "3005",
    }[(a, b)]

# Build voxel grid (x, z) -> color char (identical across y=0..3)
# z = 0 is bottom (boot sole), z = 63 is top (cap top)
grid = {}
for row_idx, row_str in enumerate(SPRITE):
    z_base = (15 - row_idx) * PX_H
    for col_idx, ch in enumerate(row_str):
        if ch == ".":
            continue
        x_base = col_idx * PX_W
        for dz in range(PX_H):
            for dx in range(PX_W):
                grid[(x_base + dx, z_base + dz)] = ch

bricks = []
for z in range(TOTAL_H):
    runs = []
    x = 0
    while x < TOTAL_W:
        ch = grid.get((x, z))
        if ch is None:
            x += 1
            continue
        x0 = x
        while x < TOTAL_W and grid.get((x, z)) == ch:
            x += 1
        runs.append((x0, x - x0, ch))

    if z % 2 == 0:
        m_front = (z // 2) % 3
        m_back = ((z // 2) + 1) % 3
        for x0, length, ch in runs:
            bricks.extend(pack_horizontal_run_dy2(x0, length, 0, z, ch, m_front))
            bricks.extend(pack_horizontal_run_dy2(x0, length, 2, z, ch, m_back))
    else:
        odd_shift = ((z // 2) % 2 == 1)
        for x0, length, ch in runs:
            bricks.extend(pack_transverse_run_dy4(x0, length, z, ch, odd_shift))

occ = {}
brick_objs = []
for idx, (x, y, z, dx, dy, ch) in enumerate(bricks):
    pnum = brick_part_num(dx, dy)
    cid, cname, hexcol = COLOR_MAP[ch]
    for ix in range(x, x + dx):
        for iy in range(y, y + dy):
            key = (ix, iy, z)
            assert key not in occ, f"Overlap at {key}"
            occ[key] = idx
    brick_objs.append({
        "id": idx,
        "x": x, "y": y, "z": z,
        "dx": dx, "dy": dy,
        "part_num": pnum,
        "part_name": PART_NAMES[pnum],
        "color_id": cid,
        "color_name": cname,
        "hex": hexcol,
    })

expected_voxels = len(grid) * DEPTH
assert len(occ) == expected_voxels, f"Voxel mismatch: {len(occ)} != {expected_voxels}"

# Strict NO-GROUND-PLANE vertical stud-lock connectivity BFS
adj = defaultdict(set)
for (ix, iy, z), bid in occ.items():
    above = occ.get((ix, iy, z + 1))
    if above is not None and above != bid:
        adj[bid].add(above)
        adj[above].add(bid)

visited = set()
components = []
for b in brick_objs:
    bid = b["id"]
    if bid in visited:
        continue
    comp = []
    q = deque([bid])
    visited.add(bid)
    while q:
        cur = q.popleft()
        comp.append(cur)
        for nxt in adj[cur]:
            if nxt not in visited:
                visited.add(nxt)
                q.append(nxt)
    components.append(comp)

components.sort(key=len, reverse=True)
num_components = len(components)
detached = sum(len(c) for c in components[1:])

print(f"Total bricks: {len(brick_objs)}")
print(f"Total voxels: {len(occ)} (expected {expected_voxels})")
print(f"Dimensions: {TOTAL_W} studs ({TOTAL_W*8.0/25.4:.2f} in) W x {DEPTH} studs ({DEPTH*8.0/25.4:.2f} in) D x {TOTAL_H} bricks ({TOTAL_H*9.6/25.4:.2f} in / {TOTAL_H*9.6/304.8:.2f} ft) H")
print(f"Strict vertical stud-lock (NO ground plane): components={num_components}, detached={detached}")
assert num_components == 1 and detached == 0, "FAILED connectivity check!"

# Build BOM
bom_counter = Counter((b["part_num"], b["color_id"]) for b in brick_objs)

# Verify every (part_num, color_id) exists in real Rebrickable inventory_parts.csv.gz
real_pairs_all = set()
with gzip.open(DATA_DIR / "inventory_parts.csv.gz", "rt", encoding="utf-8") as f:
    for r in csv.DictReader(f):
        if r["is_spare"] == "t":
            continue
        pair = (r["part_num"], int(r["color_id"]))
        if pair in bom_counter:
            real_pairs_all.add(pair)

missing = [p for p in bom_counter if p not in real_pairs_all]
print(f"Unique (part, color) BOM lines: {len(bom_counter)}, missing from Rebrickable: {len(missing)}")
assert not missing, f"Non-existent part+color combos: {missing}"

cid_to_meta = {cid: (cname, hexcol) for _, (cid, cname, hexcol) in COLOR_MAP.items()}
bom_rows = []
for (pnum, cid), qty in sorted(bom_counter.items(), key=lambda kv: (-kv[1], kv[0][1], kv[0][0])):
    cname, hexcol = cid_to_meta[cid]
    bom_rows.append({
        "part_num": pnum,
        "part_name": PART_NAMES[pnum],
        "color_id": cid,
        "color_name": cname,
        "hex": hexcol,
        "quantity": qty,
    })

by_color = Counter()
by_part = Counter()
for r in bom_rows:
    by_color[r["color_name"]] += r["quantity"]
    by_part[f"{r['part_num']} ({r['part_name']})"] += r["quantity"]

print("\nBy color:")
for k, v in by_color.most_common():
    print(f"  {k:15s}: {v:4d} ({v*100/len(brick_objs):.1f}%)")

print("\nBy brick size:")
for k, v in by_part.most_common():
    print(f"  {k:22s}: {v:4d} ({v*100/len(brick_objs):.1f}%)")

bom_data = {
    "model": "2-Foot 8-Bit Play Brick Mario",
    "sprite_pixels": {"width": 12, "height": 16},
    "scale": {
        "studs_per_pixel_x": PX_W,
        "bricks_per_pixel_z": PX_H,
        "depth_studs": DEPTH,
        "width_studs": TOTAL_W,
        "height_bricks": TOTAL_H,
        "width_mm": TOTAL_W * 8.0,
        "depth_mm": DEPTH * 8.0,
        "height_mm": round(TOTAL_H * 9.6, 1),
        "width_in": round(TOTAL_W * 8.0 / 25.4, 2),
        "depth_in": round(DEPTH * 8.0 / 25.4, 2),
        "height_in": round(TOTAL_H * 9.6 / 25.4, 2),
        "height_ft": round(TOTAL_H * 9.6 / 304.8, 2),
    },
    "connectivity": {
        "ground_plane_used": False,
        "components": num_components,
        "detached": detached,
    },
    "total_bricks": len(brick_objs),
    "unique_lots": len(bom_rows),
    "totals_by_color": dict(by_color.most_common()),
    "totals_by_part": dict(by_part.most_common()),
    "items": bom_rows,
}

with open(OUT_DIR / "bom.json", "w") as f:
    json.dump(bom_data, f, indent=2)

with open(OUT_DIR / "bom.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=["part_num", "part_name", "color_id", "color_name", "quantity"])
    w.writeheader()
    for r in bom_rows:
        w.writerow({k: r[k] for k in ["part_num", "part_name", "color_id", "color_name", "quantity"]})

with open(OUT_DIR / "model.json", "w") as f:
    json.dump({"meta": bom_data["scale"], "connectivity": bom_data["connectivity"], "bricks": brick_objs}, f)

print("\nSaved bom.json, bom.csv, model.json successfully.")
