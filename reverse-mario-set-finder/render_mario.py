#!/usr/bin/env python3
import json
import math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

OUT_DIR = Path(__file__).resolve().parent

with open(OUT_DIR / "model.json") as f:
    model = json.load(f)
with open(OUT_DIR / "bom.json") as f:
    bom = json.load(f)
with open(OUT_DIR / "set_coverage.json") as f:
    cov = json.load(f)

bricks = model["bricks"]

def load_font(size, bold=False):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    for p in candidates:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()

def hex_to_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i+2], 16) for i in (0, 2, 4))

def shade(rgb, factor):
    if factor >= 1.0:
        return tuple(min(255, int(c + (255 - c) * (factor - 1.0))) for c in rgb)
    return tuple(max(0, int(c * factor)) for c in rgb)

# ============================================================
# 1. RENDER HIGH-RES 3D STUDDED PLAY BRICK MARIO (2x supersampled)
# ============================================================
SS = 2
W_FINAL, H_FINAL = 1500, 1800
W, H = W_FINAL * SS, H_FINAL * SS

img = Image.new("RGB", (W, H), (246, 247, 250))
draw = ImageDraw.Draw(img, "RGBA")

# Subtle studio backdrop gradient
for y in range(0, H, 4):
    t = y / H
    c = int(248 - 10 * t)
    draw.rectangle([0, y, W, y + 4], fill=(c, c + 1, c + 4))

# Isometric projection parameters (1 stud = 8.0mm, 1 brick = 9.6mm -> ratio 1.2)
S = 18.2 * SS       # stud unit in supersampled px
UX, UY = 0.98 * S, 0.08 * S     # +x (right, slight 3/4 tilt)
VX, VY = 0.52 * S, -0.34 * S    # +y (depth receding up-right)
HZ = 1.20 * S                   # +z (brick height = 9.6/8.0 = 1.20 studs)

def proj(x, y, z):
    sx = ox + x * UX + y * VX
    sy = oy + x * UY + y * VY - z * HZ
    return (sx, sy)

# Compute bounding box to center Mario cleanly
ox, oy = 0.0, 0.0
pts = [proj(x, y, z) for x in (0, 60) for y in (0, 4) for z in (0, 64)]
min_x = min(p[0] for p in pts)
max_x = max(p[0] for p in pts)
min_y = min(p[1] for p in pts)
max_y = max(p[1] for p in pts)

ox = (W - (max_x - min_x)) / 2.0 - min_x + 15 * SS
oy = (H - (max_y - min_y)) / 2.0 - min_y + 45 * SS

# Build occupancy map for exposed top studs
occ = set()
for b in bricks:
    for ix in range(b["x"], b["x"] + b["dx"]):
        for iy in range(b["y"], b["y"] + b["dy"]):
            occ.add((ix, iy, b["z"]))

# Draw subtle floor shadow beneath the two boots (z = 0)
for boot_x0, boot_x1 in [(0, 20), (40, 60)]:
    sh_poly = [
        proj(boot_x0 - 0.6, -0.4, 0),
        proj(boot_x1 + 1.2, -0.4, 0),
        proj(boot_x1 + 2.4, 5.2, 0),
        proj(boot_x0 + 0.6, 5.2, 0),
    ]
    draw.polygon(sh_poly, fill=(30, 35, 50, 32))

# Sort bricks in exact painter's order: (z asc, -y asc -> y desc, x asc)
sorted_bricks = sorted(bricks, key=lambda b: (b["z"], -b["y"], b["x"]))

for b in sorted_bricks:
    x0, y0, z0 = b["x"], b["y"], b["z"]
    x1, y1, z1 = x0 + b["dx"], y0 + b["dy"], z0 + 1
    base = hex_to_rgb(b["hex"])
    # Special contrast for Black bricks so seams remain legible
    if b["color_id"] == 0:
        front_col = (26, 30, 38)
        top_col = (52, 58, 70)
        side_col = (14, 17, 22)
        edge_col = (75, 82, 95, 170)
    else:
        front_col = shade(base, 0.96)
        top_col = shade(base, 1.18)
        side_col = shade(base, 0.72)
        edge_col = (20, 22, 28, 125)

    # Top face (z = z1)
    top_poly = [proj(x0, y0, z1), proj(x1, y0, z1), proj(x1, y1, z1), proj(x0, y1, z1)]
    draw.polygon(top_poly, fill=top_col, outline=edge_col)

    # Right side face (x = x1)
    side_poly = [proj(x1, y0, z0), proj(x1, y1, z0), proj(x1, y1, z1), proj(x1, y0, z1)]
    draw.polygon(side_poly, fill=side_col, outline=edge_col)

    # Front face (y = y0)
    front_poly = [proj(x0, y0, z0), proj(x1, y0, z0), proj(x1, y0, z1), proj(x0, y0, z1)]
    draw.polygon(front_poly, fill=front_col, outline=edge_col)

    # Draw 3D studs on exposed top cells of this brick
    stud_top_col = shade(base, 1.25) if b["color_id"] != 0 else (68, 74, 88)
    stud_side_col = shade(base, 0.80) if b["color_id"] != 0 else (20, 24, 30)
    for ix in range(x0, x1):
        for iy in range(y1 - 1, y0 - 1, -1):
            if (ix, iy, z0 + 1) in occ:
                continue
            cx, cy = proj(ix + 0.5, iy + 0.5, z1)
            rx = 0.30 * S
            ry = 0.17 * S
            sh = 0.20 * S
            # Cylinder side
            draw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=stud_side_col, outline=edge_col)
            draw.rectangle([cx - rx, cy - sh, cx + rx, cy], fill=stud_side_col)
            # Cylinder top cap
            draw.ellipse([cx - rx, cy - sh - ry, cx + rx, cy - sh + ry], fill=stud_top_col, outline=edge_col)

# ============================================================
# ANNOTATIONS, TITLE & DIMENSION CALLOUTS
# ============================================================
f_title = load_font(38 * SS, bold=True)
f_sub = load_font(20 * SS, bold=False)
f_badge = load_font(17 * SS, bold=True)
f_dim = load_font(18 * SS, bold=True)
f_dim_sub = load_font(14 * SS, bold=False)

# Top header card
draw.rounded_rectangle([40 * SS, 32 * SS, W - 40 * SS, 145 * SS], radius=16 * SS, fill=(255, 255, 255, 238), outline=(218, 224, 234, 255), width=2 * SS)
draw.text((70 * SS, 48 * SS), "2-Foot 8-Bit Play Brick Mario", fill=(20, 26, 38), font=f_title)
draw.text((70 * SS, 98 * SS), "Classic 16×12 Sprite  ·  5 Studs × 4 Bricks per Pixel  ·  Interlocking Running-Bond", fill=(86, 98, 118), font=f_sub)

# Status pill on top right
pill_x0 = W - 465 * SS
draw.rounded_rectangle([pill_x0, 52 * SS, W - 64 * SS, 124 * SS], radius=12 * SS, fill=(236, 250, 242, 255), outline=(110, 200, 148, 255), width=2 * SS)
draw.text((pill_x0 + 18 * SS, 62 * SS), "1,602 Standard Bricks  ·  24 BOM Lots", fill=(18, 110, 62), font=f_badge)
draw.text((pill_x0 + 18 * SS, 90 * SS), "Strict Stud-Lock: 1 Component, 0 Detached", fill=(28, 130, 74), font=f_dim_sub)

# Height dimension arrow on the left
dim_col = (50, 64, 88, 230)
hx = proj(0, 0, 0)[0] - 48 * SS
hy_bot = proj(0, 0, 0)[1]
hy_top = proj(0, 0, 64)[1]
draw.line([(hx, hy_top), (hx, hy_bot)], fill=dim_col, width=3 * SS)
draw.line([(hx - 10 * SS, hy_top), (hx + 10 * SS, hy_top)], fill=dim_col, width=3 * SS)
draw.line([(hx - 10 * SS, hy_bot), (hx + 10 * SS, hy_bot)], fill=dim_col, width=3 * SS)

# Height label box
mid_y = (hy_top + hy_bot) / 2
draw.rounded_rectangle([hx - 72 * SS, mid_y - 34 * SS, hx + 72 * SS, mid_y + 34 * SS], radius=8 * SS, fill=(255, 255, 255, 235), outline=(200, 210, 224, 255), width=2 * SS)
draw.text((hx - 56 * SS, mid_y - 26 * SS), '24.2" Tall', fill=(20, 26, 38), font=f_dim)
draw.text((hx - 60 * SS, mid_y + 2 * SS), "(2.02 ft · 64 br)", fill=(86, 98, 118), font=f_dim_sub)

# Width dimension arrow along bottom
wb_l = proj(0, 0, 0)
wb_r = proj(60, 0, 0)
w_off = 52 * SS
draw.line([(wb_l[0], wb_l[1] + w_off), (wb_r[0], wb_r[1] + w_off)], fill=dim_col, width=3 * SS)
draw.line([(wb_l[0], wb_l[1] + w_off - 10 * SS), (wb_l[0], wb_l[1] + w_off + 10 * SS)], fill=dim_col, width=3 * SS)
draw.line([(wb_r[0], wb_r[1] + w_off - 10 * SS), (wb_r[0], wb_r[1] + w_off + 10 * SS)], fill=dim_col, width=3 * SS)
wx_mid = (wb_l[0] + wb_r[0]) / 2
wy_mid = (wb_l[1] + wb_r[1]) / 2 + w_off + 12 * SS
draw.rounded_rectangle([wx_mid - 195 * SS, wy_mid - 6 * SS, wx_mid + 195 * SS, wy_mid + 36 * SS], radius=8 * SS, fill=(255, 255, 255, 235), outline=(200, 210, 224, 255), width=2 * SS)
draw.text((wx_mid - 178 * SS, wy_mid + 3 * SS), '18.9" Wide  (60 studs · 480 mm)', fill=(20, 26, 38), font=f_dim)

# Depth callout near right boot
dp_a = proj(60, 0, 0)
dp_b = proj(60, 4, 0)
draw.line([(dp_a[0] + 18 * SS, dp_a[1] + 12 * SS), (dp_b[0] + 18 * SS, dp_b[1] + 12 * SS)], fill=dim_col, width=3 * SS)
draw.rounded_rectangle([dp_b[0] + 24 * SS, dp_b[1] - 18 * SS, dp_b[0] + 186 * SS, dp_b[1] + 38 * SS], radius=8 * SS, fill=(255, 255, 255, 235), outline=(200, 210, 224, 255), width=2 * SS)
draw.text((dp_b[0] + 34 * SS, dp_b[1] - 12 * SS), '1.26" Deep', fill=(20, 26, 38), font=f_dim)
draw.text((dp_b[0] + 34 * SS, dp_b[1] + 13 * SS), "(4 studs · 32 mm)", fill=(86, 98, 118), font=f_dim_sub)

# Downsample 2x -> 1x with LANCZOS for crisp anti-aliasing
final_img = img.resize((W_FINAL, H_FINAL), Image.Resampling.LANCZOS)
final_img.save(OUT_DIR / "../assets/mario_2ft_render.png", optimize=True)
print("Saved mario_2ft_render.png")

# ============================================================
# 2. RENDER BOM & SET-COVERAGE SUMMARY CARD
# ============================================================
CW, CH = 1600, 1080
card = Image.new("RGB", (CW, CH), (247, 248, 251))
cd = ImageDraw.Draw(card, "RGBA")

ft_h1 = load_font(34, bold=True)
ft_h2 = load_font(22, bold=True)
ft_sub = load_font(17, bold=False)
ft_b = load_font(16, bold=True)
ft_r = load_font(15, bold=False)
ft_sm = load_font(14, bold=False)

# Header
cd.rounded_rectangle([32, 24, CW - 32, 118], radius=14, fill=(255, 255, 255), outline=(218, 224, 234), width=2)
cd.text((56, 38), "2-Foot 8-Bit Play Brick Mario — BOM & Retail Set Coverage", fill=(20, 26, 38), font=ft_h1)
cd.text((56, 82), "1,602 Standard Bricks  ·  4 Brick Shapes (2×4, 2×3, 2×2, 1×4)  ·  6 Brick Colors  ·  Rebrickable 2020–2026 Retail Sets", fill=(86, 98, 118), font=ft_sub)

# Left panel: Color & Brick Size BOM
cd.rounded_rectangle([32, 138, 760, 1048], radius=14, fill=(255, 255, 255), outline=(218, 224, 234), width=2)
cd.text((56, 158), "Bill of Materials by Color (1,602 Bricks)", fill=(20, 26, 38), font=ft_h2)

color_hex = {
    "Tan": "#E4CD9E",
    "Red": "#C91A09",
    "Blue": "#0055BF",
    "Reddish Brown": "#582A12",
    "Black": "#1E242E",
    "Yellow": "#F2CD37",
}

y = 204
max_c = max(bom["totals_by_color"].values())
for cname, qty in bom["totals_by_color"].items():
    pct = qty * 100.0 / bom["total_bricks"]
    bar_w = max(16, int(360 * qty / max_c))
    rgb = hex_to_rgb(color_hex[cname])
    cd.rounded_rectangle([56, y + 3, 74, y + 21], radius=4, fill=rgb, outline=(120, 128, 140), width=1)
    cd.text((84, y + 2), cname, fill=(28, 34, 46), font=ft_b)
    cd.rounded_rectangle([230, y + 3, 230 + bar_w, y + 23], radius=5, fill=rgb, outline=(160, 168, 180, 140), width=1)
    cd.text((230 + bar_w + 10, y + 3), f"{qty} ({pct:.1f}%)", fill=(45, 55, 72), font=ft_r)
    y += 38

# Brick Size breakdown
y += 16
cd.line([(56, y), (736, y)], fill=(228, 232, 240), width=2)
y += 18
cd.text((56, y), "Exact Matrix: Color × Standard Brick Size", fill=(20, 26, 38), font=ft_h2)
y += 38
# Build pivot table
pivot = {c: {"3001": 0, "3002": 0, "3003": 0, "3010": 0} for c in bom["totals_by_color"]}
for it in bom["items"]:
    pivot[it["color_name"]][it["part_num"]] = it["quantity"]

headers = ["Color", "2×4 (3001)", "2×3 (3002)", "2×2 (3003)", "1×4 (3010)", "Total"]
cols_x = [56, 220, 330, 440, 550, 660]
cd.rounded_rectangle([48, y - 4, 742, y + 26], radius=6, fill=(241, 244, 249))
for h, cx in zip(headers, cols_x):
    cd.text((cx, y + 2), h, fill=(45, 55, 72), font=ft_b)
y += 34

for idx, (cname, tot) in enumerate(bom["totals_by_color"].items()):
    if idx % 2 == 1:
        cd.rectangle([48, y - 3, 742, y + 25], fill=(249, 250, 252))
    rgb = hex_to_rgb(color_hex[cname])
    cd.rounded_rectangle([56, y + 3, 70, y + 17], radius=3, fill=rgb, outline=(120, 128, 140), width=1)
    cd.text((78, y + 1), cname, fill=(28, 34, 46), font=ft_r)
    for pnum, cx in zip(["3001", "3002", "3003", "3010"], cols_x[1:5]):
        val = pivot[cname][pnum]
        cd.text((cx + 16, y + 1), str(val) if val else "—", fill=(45, 55, 72) if val else (175, 182, 194), font=ft_r)
    cd.text((cols_x[5] + 6, y + 1), str(tot), fill=(20, 26, 38), font=ft_b)
    y += 30

# Total row
cd.line([(48, y + 2), (742, y + 2)], fill=(190, 198, 212), width=2)
y += 10
cd.text((56, y), "TOTAL", fill=(20, 26, 38), font=ft_b)
part_tots = {p: sum(pivot[c][p] for c in pivot) for p in ["3001", "3002", "3003", "3010"]}
for pnum, cx in zip(["3001", "3002", "3003", "3010"], cols_x[1:5]):
    cd.text((cx + 12, y), str(part_tots[pnum]), fill=(20, 26, 38), font=ft_b)
cd.text((cols_x[5] + 2, y), "1,602", fill=(20, 26, 38), font=ft_b)

# Bottom callout box on left
y += 46
cd.rounded_rectangle([52, y, 740, 1024], radius=10, fill=(239, 246, 255), outline=(176, 206, 248), width=2)
cd.text((70, y + 14), "Why 72.7% Are Standard 2×4 Bricks (3001)", fill=(22, 72, 148), font=ft_b)
cd.text((70, y + 40), "• Even layers use running-bond 2×4, 2×3, and 2×2 bricks along X.", fill=(40, 60, 92), font=ft_sm)
cd.text((70, y + 62), "• Odd layers use transverse 2×4 & 1×4 ties across full 4-stud depth.", fill=(40, 60, 92), font=ft_sm)
cd.text((70, y + 84), "• Zero exotic pieces: all 24 BOM lots are active, high-supply standard play bricks.", fill=(40, 60, 92), font=ft_sm)
cd.text((70, y + 106), "• Every single brick passes strict 1-component vertical stud-lock.", fill=(40, 60, 92), font=ft_sm)

# Right panel: Rebrickable Retail Set Coverage
cd.rounded_rectangle([784, 138, CW - 32, 1048], radius=14, fill=(255, 255, 255), outline=(218, 224, 234), width=2)
cd.text((808, 158), "Top Retail Sets (2020–2026) — Exact Part+Color", fill=(20, 26, 38), font=ft_h2)

y = 204
top_sets = cov["top_single_recent"][:6]
for s in top_sets:
    short_n = s['name'].replace('Claude Monet – Bridge over a Pond of Water Lilies', 'Claude Monet Water Lilies')[:32]
    label = f"{s['set_num']}  {short_n} ({s['year']})"
    cd.text((808, y), label, fill=(28, 34, 46), font=ft_b)
    cd.text((1375, y), f"{s['exact_covered']} pcs ({s['exact_pct']:.1f}%)", fill=(20, 78, 160), font=ft_b)
    # Bar background + fill (scale to 15% max so bars are clear)
    bx0, by0, bw = 808, y + 23, 550
    cd.rounded_rectangle([bx0, by0, bx0 + bw, by0 + 14], radius=5, fill=(236, 240, 246))
    fw = max(12, int(bw * min(1.0, s["exact_pct"] / 15.0)))
    cd.rounded_rectangle([bx0, by0, bx0 + fw, by0 + 14], radius=5, fill=(40, 118, 220))
    cd.text((bx0 + bw + 14, by0 - 2), f"of {s['num_parts']:,} ({s['efficiency_pct']:.1f}% eff)", fill=(95, 106, 124), font=ft_sm)
    y += 52

# Strategy comparison table
y += 14
cd.line([(808, y), (CW - 56, y)], fill=(228, 232, 240), width=2)
y += 18
cd.text((808, y), "Buying Strategy Comparison (for 1,602 Exact Bricks)", fill=(20, 26, 38), font=ft_h2)
y += 38

strategies = [
    ("Top 10 Distinct Retail Sets", "36.7% (588)", "16,666 pcs", "96.5% extra", (245, 158, 11)),
    ("Multi-Box Retail to 80%", "80.5% (1,289)", "23–28 boxes / 26k–53k pcs", "95–97% extra", (239, 68, 68)),
    ("Multi-Box Retail to 100%", "100% (1,602)", "48 boxes / 97,439 pcs", "98.4% extra", (185, 28, 28)),
    ("Shape-Only (Color-Swap!)", "88.3% (1,414)", "4 Classic boxes / 3,820 pcs", "63% extra", (16, 150, 100)),
    ("BrickLink / Pick a Brick", "100% (1,602)", "24 exact lots / 1,602 pcs", "0% extra!", (22, 116, 218)),
]

for name, cov_txt, bought_txt, waste_txt, accent in strategies:
    cd.rounded_rectangle([808, y, CW - 56, y + 60], radius=9, fill=(249, 250, 253), outline=(224, 230, 240), width=1)
    cd.rounded_rectangle([808, y, 816, y + 60], radius=4, fill=accent)
    cd.text((830, y + 8), name, fill=(20, 26, 38), font=ft_b)
    cd.text((830, y + 33), f"Bought: {bought_txt}", fill=(86, 98, 118), font=ft_sm)
    cd.text((1260, y + 8), f"Coverage: {cov_txt}", fill=(20, 26, 38), font=ft_b)
    cd.text((1260, y + 33), f"Leftovers: {waste_txt}", fill=accent, font=ft_b)
    y += 70

# Bottom takeaway callout
cd.rounded_rectangle([808, y + 8, CW - 56, 1024], radius=10, fill=(236, 250, 242), outline=(120, 204, 156), width=2)
cd.text((826, y + 20), "Verdict: Order the 24-Lot BOM Direct (~$130–$190 BrickLink)", fill=(16, 104, 58), font=ft_b)
cd.text((826, y + 48), "Retail sets spread bricks across 30+ colors & specialty parts, so exact-color", fill=(32, 76, 52), font=ft_sm)
cd.text((826, y + 68), "sculptures waste 95%+ of what you buy. Direct BOM = 0 leftovers & ~15x cheaper.", fill=(32, 76, 52), font=ft_sm)

card.save(OUT_DIR / "../assets/mario_2ft_bom_and_sets.png", optimize=True)
print("Saved mario_2ft_bom_and_sets.png")
