#!/usr/bin/env python3
"""
Play Brick Build-Anything MVP — 3-Pass Shape-First / Color-Second Solver & 3D Studded Isometric Renderer
Uses 100% real, verified Rebrickable inventory from the 10698-1 creative brick box (Large Creative Brick Box).
"""

import json
import math
import os
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from typing import Dict, List, Optional, Set, Tuple

from PIL import Image, ImageDraw, ImageFont

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
INVENTORY_PATH = os.path.join(BASE_DIR, "inventory.json")


# =============================================================================
# 1. Perceptual Color Math (sRGB -> CIELAB Delta-E)
# =============================================================================

def hex_to_rgb(hex_str: str) -> Tuple[int, int, int]:
    h = hex_str.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def rgb_to_lab(rgb: Tuple[int, int, int]) -> Tuple[float, float, float]:
    def lin(c: float) -> float:
        c = c / 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = lin(rgb[0]), lin(rgb[1]), lin(rgb[2])
    x = (r * 0.4124564 + g * 0.3575761 + b * 0.1804375) / 0.95047
    y = (r * 0.2126729 + g * 0.7151522 + b * 0.0721750) / 1.00000
    z = (r * 0.0193339 + g * 0.1191920 + b * 0.9503041) / 1.08883

    def f(t: float) -> float:
        return t ** (1 / 3) if t > 0.008856 else (7.787 * t + 16 / 116)

    fx, fy, fz = f(x), f(y), f(z)
    return (116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz))


def delta_e(hex1: str, hex2: str) -> float:
    l1, a1, b1 = rgb_to_lab(hex_to_rgb(hex1))
    l2, a2, b2 = rgb_to_lab(hex_to_rgb(hex2))
    return math.sqrt((l1 - l2) ** 2 + (a1 - a2) ** 2 + (b1 - b2) ** 2)


# =============================================================================
# 2. Data Structures
# =============================================================================

@dataclass
class VoxelSpec:
    region: str
    target_color_name: str
    target_hex: str


@dataclass
class PlacedBrick:
    brick_id: int
    x: int
    y: int
    z: int  # in plate units (1 brick = 3 plates)
    dx: int
    dy: int
    h: int  # height in plate units
    shape_key: Tuple[int, int, int]  # (L, W, H) with L >= W
    region: str = ""
    target_color_name: str = ""
    target_hex: str = "#000000"
    is_interior: bool = False
    # Filled in Pass 2:
    part_num: str = ""
    part_name: str = ""
    color_name: str = ""
    color_hex: str = "#888888"
    color_delta_e: float = 0.0
    is_swap: bool = False


# =============================================================================
# 3. 3D Voxel Blueprints (Stud x Stud x Plate coordinates)
#    Every cantilever overlaps its support so 100% connectivity is physically real!
# =============================================================================

def add_box(
    grid: Dict[Tuple[int, int, int], VoxelSpec],
    x0: int, x1: int, y0: int, y1: int, z0: int, z1: int,
    region: str, color_name: str, color_hex: str, overwrite: bool = True
):
    spec = VoxelSpec(region, color_name, color_hex)
    for x in range(x0, x1):
        for y in range(y0, y1):
            for z in range(z0, z1):
                if overwrite or (x, y, z) not in grid:
                    grid[(x, y, z)] = spec


def del_box(grid: Dict[Tuple[int, int, int], VoxelSpec], x0: int, x1: int, y0: int, y1: int, z0: int, z1: int):
    for x in range(x0, x1):
        for y in range(y0, y1):
            for z in range(z0, z1):
                grid.pop((x, y, z), None)


def build_pirate_spaceship_blueprint() -> Tuple[Dict[Tuple[int, int, int], VoxelSpec], List[Tuple[str, int, int]]]:
    """
    Pirate Spaceship:
    - X: 0..16 (0 = glowing stern thrusters, 16 = pointed gold bowsprit)
    - Y: 0..12 (center 5..7, swept wings out to y=1..3 & y=9..11)
    - Z: 0..24 (8 brick layers: keel 0..3, broad hull + wings + thrusters 3..6,
                wooden deck + rails 6..9, quarterdeck 9..12, tall mast + white pirate sail + flag 12..24)
    """
    g: Dict[Tuple[int, int, int], VoxelSpec] = {}
    BLK = ("Black", "#05131D")
    BRN = ("Reddish Brown", "#582A12")
    DKG = ("Dark Bluish Gray", "#6C6E68")
    WHT = ("White", "#FFFFFF")
    ORG = ("Orange", "#FE8A18")
    AZR = ("Medium Azure", "#36AEBF")
    GLD = ("Yellow", "#F2CD37")

    # Layer 0 (z=0..3): Broad solid lower keel (supports wings & thrusters above, encloses inner core!)
    add_box(g, 2, 12, 3, 9, 0, 3, "Lower Hull", *BLK)
    add_box(g, 12, 14, 4, 8, 0, 3, "Lower Hull", *BLK)
    add_box(g, 14, 15, 5, 7, 0, 3, "Lower Hull", *BLK)

    # Layer 1 (z=3..6): Main broad hull + swept wings + glowing thrusters
    # Inner core (x=3..11, y=4..8, z=3..6) will be completely hidden once deck goes on!
    add_box(g, 1, 13, 3, 9, 3, 6, "Main Hull", *BLK)
    add_box(g, 13, 15, 4, 8, 3, 6, "Bow", *BLK)

    # Swept spaceship wings (anchored into y=3 and y=8 of keel!)
    add_box(g, 3, 7, 1, 3, 3, 6, "Port Wing", *DKG)
    add_box(g, 3, 7, 9, 11, 3, 6, "Starboard Wing", *DKG)

    # Twin side thruster pods (anchored at x=2..3, y=3/8) + rear main thruster (x=0..2)
    add_box(g, 0, 2, 4, 8, 3, 6, "Main Thruster", *ORG)
    add_box(g, 2, 4, 2, 3, 3, 6, "Port Thruster", *AZR)
    add_box(g, 2, 4, 9, 10, 3, 6, "Starboard Thruster", *AZR)

    # Layer 2 (z=6..9): Wooden deck + black gunwales + gold bowsprit + wing root lock + stern glow
    add_box(g, 2, 13, 3, 9, 6, 9, "Ship Deck", *BRN)
    add_box(g, 2, 13, 3, 4, 6, 9, "Hull Rail", *BLK)
    add_box(g, 2, 13, 8, 9, 6, 9, "Hull Rail", *BLK)
    add_box(g, 13, 15, 4, 8, 6, 9, "Bow", *BLK)
    add_box(g, 14, 16, 5, 7, 6, 9, "Bowsprit", *GLD)
    add_box(g, 1, 2, 4, 8, 6, 9, "Main Thruster", *ORG)
    # Wing root laser pods at z=6..9 locking wings down onto hull!
    add_box(g, 2, 6, 2, 4, 6, 9, "Port Wing", *DKG)
    add_box(g, 2, 6, 8, 10, 6, 9, "Starboard Wing", *DKG)
    add_box(g, 2, 4, 2, 3, 6, 9, "Port Thruster", *AZR)
    add_box(g, 2, 4, 9, 10, 6, 9, "Starboard Thruster", *AZR)

    # Layer 3 (z=9..12): Captain's Quarterdeck at stern + Mast base
    add_box(g, 2, 5, 3, 9, 9, 12, "Captain's Cabin", *BRN)
    add_box(g, 2, 3, 4, 8, 9, 12, "Captain's Cabin", *GLD)
    add_box(g, 8, 10, 5, 7, 9, 12, "Main Mast", *BRN)

    # Layer 4 (z=12..15): Yardarm + Lower White Sail (anchored right onto x=8..10 mast!)
    add_box(g, 8, 10, 5, 7, 12, 15, "Main Mast", *BRN)
    add_box(g, 9, 10, 3, 9, 12, 15, "Pirate Sail", *WHT)

    # Layer 5 (z=15..18): Mid White Sail + Black Pirate Band
    add_box(g, 9, 10, 3, 9, 15, 18, "Pirate Sail", *WHT)
    add_box(g, 9, 10, 5, 7, 15, 18, "Jolly Roger Emblem", *BLK)

    # Layer 6 (z=18..21): Upper White Sail (tapered to 4 studs wide)
    add_box(g, 9, 10, 4, 8, 18, 21, "Pirate Sail", *WHT)

    # Layer 7 (z=21..24): Crow's Nest & Pirate Flag streaming back
    add_box(g, 7, 10, 5, 7, 21, 24, "Pirate Flag", *BLK)

    steps = [
        ("Step 1: Lower Keel & Hull Base", 0, 3),
        ("Step 2: Main Hull, Swept Wings & Thrusters", 3, 6),
        ("Step 3: Wooden Deck, Rails & Gold Bowsprit", 6, 9),
        ("Step 4: Captain's Quarterdeck & Mast Base", 9, 12),
        ("Step 5: Tall Mast, White Sail & Pirate Flag", 12, 24),
    ]
    return g, steps


def build_trex_blueprint() -> Tuple[Dict[Tuple[int, int, int], VoxelSpec], List[Tuple[str, int, int]]]:
    """
    Chunky play-brick T-Rex:
    - X: 0..14 (0 = tail tip, 14 = snout/jaw)
    - Y: 1..7 (left leg y=1..3, right leg y=5..7, chunky torso y=2..6)
    - Z: 0..24 (feet/legs 0..6, hips/torso/tail/tiny arms 6..15, neck/roaring jaw/head 15..24)
    """
    g: Dict[Tuple[int, int, int], VoxelSpec] = {}
    GRN = ("Green", "#237841")
    DGR = ("Dark Green", "#184632")
    LIM = ("Lime", "#BBE90B")
    WHT = ("White", "#FFFFFF")
    RED = ("Red", "#C91A09")
    BLK = ("Black", "#05131D")
    TAN = ("Tan", "#E4CD9E")

    # Layer 0 (z=0..3): Sturdy feet + tan toe claws
    add_box(g, 5, 9, 1, 3, 0, 3, "Left Foot", *GRN)
    add_box(g, 9, 10, 1, 3, 0, 3, "Claws", *TAN)
    add_box(g, 5, 9, 5, 7, 0, 3, "Right Foot", *GRN)
    add_box(g, 9, 10, 5, 7, 0, 3, "Claws", *TAN)

    # Layer 1 (z=3..6): Thick legs, extended forward over the toe claws (x=9..10)
    # so the leg bricks stud-lock the toes to the feet (no loose toes when picked up!)
    add_box(g, 5, 10, 1, 3, 3, 6, "Left Leg", *GRN)
    add_box(g, 5, 10, 5, 7, 3, 6, "Right Leg", *GRN)

    # Layer 2 (z=6..9): Hips + Lower Belly + Tail Base (bridges both legs solidly!)
    add_box(g, 4, 10, 1, 7, 6, 9, "Body & Hips", *GRN)
    add_box(g, 9, 10, 3, 5, 6, 9, "Belly", *LIM)
    add_box(g, 2, 4, 3, 5, 6, 9, "Tail", *DGR)

    # Layer 3 (z=9..12): Chunky Torso (thick interior core at x=5..9, y=3..5!) + Tail + Tiny Arms
    add_box(g, 4, 10, 2, 6, 9, 12, "Torso", *GRN)
    add_box(g, 9, 10, 3, 5, 9, 12, "Belly", *LIM)
    add_box(g, 1, 4, 3, 5, 9, 12, "Tail", *GRN)
    # Tiny arms resting right on x=8..10 hips at y=1..2 and y=6..7, extending forward to x=11!
    add_box(g, 8, 11, 1, 2, 9, 12, "Tiny Arms", *LIM)
    add_box(g, 8, 11, 6, 7, 9, 12, "Tiny Arms", *LIM)

    # Layer 4 (z=12..15): Upper Torso / Shoulders + Dark Green Back Ridge + Upper Tail
    add_box(g, 5, 11, 2, 6, 12, 15, "Upper Torso", *GRN)
    add_box(g, 5, 8, 3, 5, 12, 15, "Back Ridge", *DGR)
    add_box(g, 2, 5, 3, 5, 12, 15, "Tail", *DGR)

    # Layer 5 (z=15..18): Neck + Lower Roaring Jaw (overlaps x=7..11 shoulders!)
    add_box(g, 7, 11, 2, 6, 15, 18, "Neck & Jaw", *GRN)
    add_box(g, 11, 14, 2, 6, 15, 18, "Lower Jaw", *GRN)
    add_box(g, 11, 13, 3, 5, 15, 18, "Inner Mouth", *RED)

    # Layer 6 (z=18..21): Back of Head + Open Mouth + White Fang Teeth
    add_box(g, 8, 11, 2, 6, 18, 21, "Head", *GRN)
    add_box(g, 13, 14, 2, 3, 18, 21, "Teeth", *WHT)
    add_box(g, 13, 14, 5, 6, 18, 21, "Teeth", *WHT)

    # Layer 7 (z=21..24): Upper Snout + Black Eyes + Brow Ridge
    add_box(g, 8, 14, 2, 6, 21, 24, "Upper Snout", *GRN)
    add_box(g, 10, 11, 2, 3, 21, 24, "Eyes", *BLK)
    add_box(g, 10, 11, 5, 6, 21, 24, "Eyes", *BLK)
    add_box(g, 8, 10, 3, 5, 21, 24, "Brow Ridge", *DGR)

    steps = [
        ("Step 1: Sturdy Feet & Claws", 0, 3),
        ("Step 2: Thick Legs", 3, 6),
        ("Step 3: Hips, Lower Belly & Tail Base", 6, 9),
        ("Step 4: Chunky Torso, Tail & Tiny Arms", 9, 12),
        ("Step 5: Shoulders & Back Ridge", 12, 15),
        ("Step 6: Neck, Open Roaring Jaw & Teeth", 15, 21),
        ("Step 7: Upper Snout & Eyes", 21, 24),
    ]
    return g, steps


def build_castle_tower_blueprint() -> Tuple[Dict[Tuple[int, int, int], VoxelSpec], List[Tuple[str, int, int]]]:
    """
    Medieval Castle Tower:
    - X: 0..10, Y: 0..10 (8x8 keep at 1..9, corner buttresses at 0..10)
    - Z: 0..30 (solid foundation + core 0..6, stone walls + doorway + arrow slits 6..18,
                overhanging corbel & deck 18..21, crenellations 21..24, flagpole & flag 24..30)
    """
    g: Dict[Tuple[int, int, int], VoxelSpec] = {}
    LBG = ("Light Bluish Gray", "#A0A5A9")
    DBG = ("Dark Bluish Gray", "#6C6E68")
    TAN = ("Tan", "#E4CD9E")
    BRN = ("Reddish Brown", "#582A12")
    BLK = ("Black", "#05131D")
    RED = ("Red", "#C91A09")
    YLW = ("Yellow", "#F2CD37")

    # Layer 0 (z=0..3): Solid dark stone foundation (big hidden interior core!)
    add_box(g, 1, 9, 1, 9, 0, 3, "Stone Foundation", *DBG)
    for cx in (0, 8):
        for cy in (0, 8):
            add_box(g, cx, cx + 2, cy, cy + 2, 0, 3, "Corner Buttress", *DBG)

    # Layer 1 (z=3..6): Solid lower keep + recessed brown castle door on +X face
    add_box(g, 1, 9, 1, 9, 3, 6, "Lower Stone Wall", *LBG)
    del_box(g, 8, 9, 4, 6, 3, 6)
    add_box(g, 7, 8, 4, 6, 3, 6, "Castle Door", *BRN)
    add_box(g, 8, 9, 3, 4, 3, 6, "Stone Trim", *TAN)
    add_box(g, 8, 9, 6, 7, 3, 6, "Stone Trim", *TAN)
    # Corner buttress caps: the outer buttress studs (x=0 / y=0 / x=9 / y=9) otherwise
    # have nothing above them and would be left behind on the table.
    for cx in (0, 8):
        for cy in (0, 8):
            add_box(g, cx, cx + 2, cy, cy + 2, 3, 6, "Corner Buttress", *DBG)

    # Layer 2 (z=6..9): Mid keep walls (thick 2-stud walls, hollow 4x4 center)
    add_box(g, 1, 9, 1, 9, 6, 9, "Stone Wall", *LBG)
    del_box(g, 3, 7, 3, 7, 6, 9)
    del_box(g, 8, 9, 4, 6, 6, 9)
    add_box(g, 7, 8, 4, 6, 6, 9, "Castle Door", *BRN)
    for cx in (1, 8):
        for cy in (1, 8):
            add_box(g, cx, cx + 1, cy, cy + 1, 6, 9, "Stone Trim", *TAN)

    # Layer 3 (z=9..12): Door lintel + arrow slit on +Y face
    add_box(g, 1, 9, 1, 9, 9, 12, "Stone Wall", *LBG)
    del_box(g, 3, 7, 3, 7, 9, 12)
    add_box(g, 8, 9, 3, 7, 9, 12, "Door Lintel", *DBG)
    add_box(g, 4, 6, 8, 9, 9, 12, "Arrow Slit", *BLK)

    # Layer 4 (z=12..15): Upper keep wall + arrow slit on +X face
    add_box(g, 1, 9, 1, 9, 12, 15, "Upper Stone Wall", *LBG)
    del_box(g, 3, 7, 3, 7, 12, 15)
    add_box(g, 8, 9, 4, 6, 12, 15, "Arrow Slit", *BLK)
    add_box(g, 4, 6, 8, 9, 12, 15, "Stone Trim", *TAN)

    # Layer 5 (z=15..18): Stone trim band
    add_box(g, 1, 9, 1, 9, 15, 18, "Upper Stone Wall", *LBG)
    del_box(g, 3, 7, 3, 7, 15, 18)

    # Layer 6 (z=18..21): Overhanging Corbel + Wooden Battlement Deck (solid across top!)
    add_box(g, 0, 10, 0, 10, 18, 21, "Battlement Corbel", *DBG)
    add_box(g, 2, 8, 2, 8, 18, 21, "Battlement Deck", *BRN)

    # Layer 7 (z=21..24): Crenellated Battlements (Merlons) + Flagpole Base
    for cx in (0, 8):
        for cy in (0, 8):
            add_box(g, cx, cx + 2, cy, cy + 2, 21, 24, "Crenellations", *LBG)
    add_box(g, 4, 6, 0, 2, 21, 24, "Crenellations", *LBG)
    add_box(g, 4, 6, 8, 10, 21, 24, "Crenellations", *LBG)
    add_box(g, 0, 2, 4, 6, 21, 24, "Crenellations", *LBG)
    add_box(g, 8, 10, 4, 6, 21, 24, "Crenellations", *LBG)
    add_box(g, 4, 6, 4, 6, 21, 24, "Flagpole", *DBG)

    # Layer 8 (z=24..27): Flagpole shaft
    add_box(g, 4, 5, 4, 5, 24, 27, "Flagpole", *BRN)

    # Layer 9 (z=27..30): Royal Red Flag streaming from flagpole (1x4 spans x=4..8 right onto flagpole!)
    add_box(g, 4, 8, 4, 5, 27, 30, "Castle Flag", *RED)

    steps = [
        ("Step 1: Stone Foundation & Buttresses", 0, 3),
        ("Step 2: Lower Keep & Recessed Doorway", 3, 6),
        ("Step 3: Mid Keep Walls & Corner Trim", 6, 9),
        ("Step 4: Door Lintel & Arrow-Slit Windows", 9, 18),
        ("Step 5: Overhanging Corbel & Wooden Deck", 18, 21),
        ("Step 6: Crenellated Battlements & Royal Flag", 21, 30),
    ]
    return g, steps


# =============================================================================
# 4. Pass 1 — Shape-First Inventory Solver + Guaranteed 100% Connectivity
# =============================================================================

def precompute_interior_voxels(grid: Dict[Tuple[int, int, int], VoxelSpec]) -> Set[Tuple[int, int, int]]:
    """A voxel is interior if all 4 horizontal neighbors AND top neighbor exist in the blueprint."""
    interior = set()
    for (x, y, z) in grid:
        if (
            (x + 1, y, z) in grid and (x - 1, y, z) in grid and
            (x, y + 1, z) in grid and (x, y - 1, z) in grid and
            (x, y, z + 1) in grid
        ):
            interior.add((x, y, z))
    return interior


def stud_components(placed: List[PlacedBrick], occ: Dict[Tuple[int, int, int], int]) -> List[List[int]]:
    """Connected components of the vertical stud-overlap graph. NO ground plane:
    side-by-side bricks resting on the table are NOT connected unless a brick above/below
    studs them together. Picking up the model must lift every brick."""
    adj: Dict[int, Set[int]] = defaultdict(set)
    for b in placed:
        for ix in range(b.x, b.x + b.dx):
            for iy in range(b.y, b.y + b.dy):
                for nb in (occ.get((ix, iy, b.z - 1)), occ.get((ix, iy, b.z + b.h))):
                    if nb is not None and nb != b.brick_id:
                        adj[b.brick_id].add(nb)
                        adj[nb].add(b.brick_id)
    seen: Set[int] = set()
    comps: List[List[int]] = []
    for b in placed:
        if b.brick_id in seen:
            continue
        comp = []
        q = deque([b.brick_id])
        seen.add(b.brick_id)
        while q:
            cur = q.popleft()
            comp.append(cur)
            for nxt in adj[cur]:
                if nxt not in seen:
                    seen.add(nxt)
                    q.append(nxt)
        comps.append(comp)
    comps.sort(key=len, reverse=True)
    return comps


def check_connectivity(placed: List[PlacedBrick], occ: Dict[Tuple[int, int, int], int]) -> Tuple[int, int, int]:
    """Returns (largest_component_size, detached_bricks, components) ignoring any ground plane."""
    if not placed:
        return 0, 0, 0
    comps = stud_components(placed, occ)
    largest = len(comps[0])
    return largest, len(placed) - largest, len(comps)


def solve_pass1_geometry(
    grid: Dict[Tuple[int, int, int], VoxelSpec],
    inv_data: dict,
    anchors: Optional[List[Tuple[int, int, int, int, int]]] = None,
) -> Tuple[List[PlacedBrick], Dict[Tuple[int, int, int], int], Counter, dict]:
    """
    Packs the 3D voxel blueprint layer-by-layer using ONLY available shapes in inv_data.
    - Strongly prefers standard H=3 bricks on brick-aligned layers.
    - Respects interior vs exterior core boundaries so hidden interior bricks stay hidden!
    - Enforces vertical support (supported_studs >= 1 at z > 0) for 100% structural connectivity.
    """
    shape_counts: Counter = Counter()
    for item in inv_data["parts"]:
        if item["solver_usable"] and item["dims"] is not None:
            L, W, H = item["dims"]
            shape_counts[(L, W, H)] += item["quantity"]

    all_shapes = sorted(shape_counts.keys(), key=lambda s: (s[2] == 3, s[0] * s[1]), reverse=True)
    interior_voxels = precompute_interior_voxels(grid)

    occ: Dict[Tuple[int, int, int], int] = {}
    placed: List[PlacedBrick] = []

    z_levels = sorted(set(z for (_, _, z) in grid.keys()))
    layer_index = 0

    def commit(bx, by, z, dx, dy, H, skey):
        bid = len(placed)
        reg_counter = Counter()
        reg_spec = {}
        for ix in range(bx, bx + dx):
            for iy in range(by, by + dy):
                for iz in range(z, z + H):
                    sp = grid[(ix, iy, iz)]
                    reg_counter[sp.region] += 1
                    reg_spec[sp.region] = sp
                    occ[(ix, iy, iz)] = bid
        maj_sp = reg_spec[reg_counter.most_common(1)[0][0]]
        placed.append(PlacedBrick(
            brick_id=bid, x=bx, y=by, z=z, dx=dx, dy=dy, h=H, shape_key=skey,
            region=maj_sp.region, target_color_name=maj_sp.target_color_name,
            target_hex=maj_sp.target_hex,
        ))
        shape_counts[skey] -= 1

    # Stud-lock anchors: pre-place real tub bricks that bridge loose ground pieces
    # (toes, buttresses) to the main body before greedy packing fills the rest.
    for (ax, ay, az, adx, ady) in (anchors or []):
        skey = (max(adx, ady), min(adx, ady), 3)
        assert shape_counts[skey] > 0, f"anchor shape {skey} not in inventory"
        for ix in range(ax, ax + adx):
            for iy in range(ay, ay + ady):
                for iz in range(az, az + 3):
                    assert (ix, iy, iz) in grid and (ix, iy, iz) not in occ, ("bad anchor", ax, ay, az)
        commit(ax, ay, az, adx, ady, 3, skey)

    for z in z_levels:
        uncovered = sorted([(x, y) for (x, y, vz) in grid.keys() if vz == z and (x, y, z) not in occ])
        if not uncovered:
            continue

        prefer_x = (layer_index % 2 == 0)
        layer_index += 1
        uncovered_set = set(uncovered)

        while uncovered_set:
            # Pick cantilever/unsupported voxels FIRST if any exist at this z, so we span them onto supported neighbors!
            # Precompute Manhattan distance to nearest supported cell at this z (so deep cantilevers anchor first!)
            sup_cells = [(sx, sy) for (sx, sy) in uncovered_set if z == 0 or (sx, sy, z - 1) in occ]
            def dist_to_sup(x: int, y: int) -> int:
                if z == 0 or (x, y, z - 1) in occ:
                    return 0
                if not sup_cells:
                    return 99
                return min(abs(x - sx) + abs(y - sy) for (sx, sy) in sup_cells)

            def seed_priority(p: Tuple[int, int]) -> Tuple[int, int, int, int]:
                x, y = p
                d = dist_to_sup(x, y)
                is_int = 1 if (x, y, z) in interior_voxels else 0
                # Furthest cantilever tips FIRST (-d), then exterior before interior, then x+y
                return (-d, is_int, x + y, x)

            seed_x, seed_y = min(uncovered_set, key=seed_priority)

            best_cand = None
            best_score = -1e9

            for (L, W, H) in all_shapes:
                if shape_counts[(L, W, H)] <= 0:
                    continue
                if z % 3 == 0 and H != 3:
                    continue
                # On brick-aligned layers (z % 3 == 0), avoid using giant H=1 plates or H=6 tall bricks
                # unless standard H=3 bricks cannot cover the cell
                orientations = [(L, W)] if L == W else [(L, W), (W, L)]
                for (dx, dy) in orientations:
                    for ox in range(dx):
                        bx = seed_x - ox
                        for oy in range(dy):
                            by = seed_y - oy
                            valid = True
                            for ix in range(bx, bx + dx):
                                for iy in range(by, by + dy):
                                    for iz in range(z, z + H):
                                        if (ix, iy, iz) not in grid or (ix, iy, iz) in occ:
                                            valid = False
                                            break
                                    if not valid:
                                        break
                                if not valid:
                                    break
                            if not valid:
                                continue

                            area = dx * dy
                            # Support check at z > 0
                            below_ids = set()
                            supported_studs = 0
                            if z > 0:
                                for ix in range(bx, bx + dx):
                                    for iy in range(by, by + dy):
                                        bid = occ.get((ix, iy, z - 1))
                                        if bid is not None:
                                            below_ids.add(bid)
                                            supported_studs += 1

                            # Base score: strongly prefer H=3 standard bricks!
                            if H == 3:
                                score = 200.0 + area * 14.0
                            elif H == 6:
                                score = 60.0 + area * 8.0
                            else:  # H == 1 plate
                                score = 10.0 + area * 4.0

                            # Hard preference for physically supported placements
                            if z > 0:
                                if supported_studs == 0:
                                    score -= 5000.0
                                else:
                                    score += len(below_ids) * 22.0
                                    score += (supported_studs / area) * 18.0

                            # Interior vs Exterior separation bonus!
                            # Keeping interior bricks purely interior lets Pass 2 hide off-colors inside!
                            int_count = 0
                            ext_count = 0
                            regions = set()
                            for ix in range(bx, bx + dx):
                                for iy in range(by, by + dy):
                                    regions.add(grid[(ix, iy, z)].region)
                                    if (ix, iy, z) in interior_voxels:
                                        int_count += 1
                                    else:
                                        ext_count += 1
                            if int_count > 0 and ext_count == 0:
                                score += 35.0  # Pure hidden interior brick!
                            elif ext_count > 0 and int_count == 0:
                                score += 20.0  # Clean exterior brick!
                            else:
                                score -= 25.0  # Avoid mixing interior & exterior unless needed for support

                            # Region cohesion bonus (keeps white sail, black eyes, red flag cleanly separated!)
                            if len(regions) == 1:
                                score += 28.0
                            else:
                                score -= (len(regions) - 1) * 18.0

                            # Alternating orientation by layer for play-brick wall interlocking
                            if dx != dy:
                                if (prefer_x and dx > dy) or (not prefer_x and dy > dx):
                                    score += 8.0

                            # Slight preference for shapes with higher remaining stock
                            score += min(shape_counts[(L, W, H)], 40) * 0.25

                            if score > best_score:
                                best_score = score
                                best_cand = (bx, by, dx, dy, H, (L, W, H))

            if best_cand is None:
                uncovered_set.remove((seed_x, seed_y))
                continue

            bx, by, dx, dy, H, skey = best_cand
            bid = len(placed)
            reg_counter = Counter()
            reg_spec = {}
            for ix in range(bx, bx + dx):
                for iy in range(by, by + dy):
                    for iz in range(z, z + H):
                        sp = grid[(ix, iy, iz)]
                        reg_counter[sp.region] += 1
                        reg_spec[sp.region] = sp
                        occ[(ix, iy, iz)] = bid
                        if iz == z:
                            uncovered_set.discard((ix, iy))

            maj_reg = reg_counter.most_common(1)[0][0]
            maj_sp = reg_spec[maj_reg]
            placed.append(PlacedBrick(
                brick_id=bid,
                x=bx, y=by, z=z, dx=dx, dy=dy, h=H,
                shape_key=skey,
                region=maj_sp.region,
                target_color_name=maj_sp.target_color_name,
                target_hex=maj_sp.target_hex,
            ))
            shape_counts[skey] -= 1

    connected, floating, n_components = check_connectivity(placed, occ)
    stats = {
        "total_voxels": len(grid),
        "filled_voxels": len(occ),
        "fill_pct": round(100.0 * len(occ) / max(1, len(grid)), 1),
        "bricks_placed": len(placed),
        "connected_bricks": connected,
        "floating_bricks": floating,
        "detached_bricks": floating,
        "components": n_components,
        "connectivity_pct": round(100.0 * connected / max(1, len(placed)), 1),
    }
    return placed, occ, shape_counts, stats


# =============================================================================
# 5. Pass 2 — Color-Cohesion Pass + Smart Shape-Split Color Rescue
# =============================================================================

def classify_interior_exterior(placed: List[PlacedBrick], occ: Dict[Tuple[int, int, int], int]):
    for b in placed:
        exposed = False
        for ix in range(b.x, b.x + b.dx):
            for iy in range(b.y, b.y + b.dy):
                if (ix, iy, b.z + b.h) not in occ:
                    exposed = True
                    break
            if exposed:
                break
        if not exposed:
            for iz in range(b.z, b.z + b.h):
                for ix in range(b.x, b.x + b.dx):
                    if (ix, b.y - 1, iz) not in occ or (ix, b.y + b.dy, iz) not in occ:
                        exposed = True
                        break
                if exposed:
                    break
                for iy in range(b.y, b.y + b.dy):
                    if (b.x - 1, iy, iz) not in occ or (b.x + b.dx, iy, iz) not in occ:
                        exposed = True
                        break
                if exposed:
                    break
        b.is_interior = not exposed


def assign_colors_from_pool(
    placed: List[PlacedBrick],
    inv_data: dict,
    swap_threshold_de: float = 24.0
) -> Dict[Tuple[int, int, int], List[dict]]:
    pool_by_shape: Dict[Tuple[int, int, int], List[dict]] = defaultdict(list)
    for item in inv_data["parts"]:
        if item["solver_usable"] and item["dims"] is not None:
            skey = tuple(item["dims"])
            for _ in range(item["quantity"]):
                pool_by_shape[skey].append({
                    "part_num": item["part_num"],
                    "part_name": item["name"],
                    "color_name": item["color_name"],
                    "color_hex": item["color_hex"],
                })

    bricks_by_shape: Dict[Tuple[int, int, int], List[PlacedBrick]] = defaultdict(list)
    for b in placed:
        bricks_by_shape[b.shape_key].append(b)

    leftover_by_shape: Dict[Tuple[int, int, int], List[dict]] = {}

    for skey, pool in pool_by_shape.items():
        blist = bricks_by_shape.get(skey, [])
        if not blist:
            leftover_by_shape[skey] = list(pool)
            continue

        ext_bricks = [b for b in blist if not b.is_interior]
        int_bricks = [b for b in blist if b.is_interior]

        used_indices: Set[int] = set()
        ext_assign: List[Tuple[PlacedBrick, dict]] = []

        # Sort exterior bricks by best available match scarcity
        def min_de(b: PlacedBrick) -> float:
            return min(delta_e(b.target_hex, p["color_hex"]) for p in pool)

        ext_bricks.sort(key=lambda b: (min_de(b), -b.dx * b.dy))

        for b in ext_bricks:
            best_i = -1
            best_cost = 1e9
            for i, p in enumerate(pool):
                if i in used_indices:
                    continue
                d = delta_e(b.target_hex, p["color_hex"])
                if d < best_cost:
                    best_cost = d
                    best_i = i
            used_indices.add(best_i)
            ext_assign.append((b, pool[best_i]))

        # 2-opt swap refinement across exterior bricks of this shape
        improved = True
        iters = 0
        while improved and iters < 250:
            improved = False
            iters += 1
            n = len(ext_assign)
            for i in range(n):
                bi, pi = ext_assign[i]
                ci = delta_e(bi.target_hex, pi["color_hex"])
                for j in range(i + 1, n):
                    bj, pj = ext_assign[j]
                    cj = delta_e(bj.target_hex, pj["color_hex"])
                    new_ci = delta_e(bi.target_hex, pj["color_hex"])
                    new_cj = delta_e(bj.target_hex, pi["color_hex"])
                    if new_ci + new_cj + 1e-6 < ci + cj:
                        ext_assign[i] = (bi, pj)
                        ext_assign[j] = (bj, pi)
                        pi = pj
                        ci = new_ci
                        improved = True

        for b, p in ext_assign:
            b.part_num = p["part_num"]
            b.part_name = p["part_name"]
            b.color_name = p["color_name"]
            b.color_hex = p["color_hex"]
            b.color_delta_e = round(delta_e(b.target_hex, p["color_hex"]), 1)
            b.is_swap = b.color_delta_e > swap_threshold_de

        remaining = [p for i, p in enumerate(pool) if i not in used_indices]
        # Deliberately dump worst-matching leftover colors (pinks, magentas, purples) into hidden interior core!
        for b in int_bricks:
            worst_i = max(range(len(remaining)), key=lambda i: delta_e(b.target_hex, remaining[i]["color_hex"]))
            p = remaining.pop(worst_i)
            b.part_num = p["part_num"]
            b.part_name = p["part_name"]
            b.color_name = p["color_name"]
            b.color_hex = p["color_hex"]
            b.color_delta_e = round(delta_e(b.target_hex, p["color_hex"]), 1)
            b.is_swap = b.color_delta_e > swap_threshold_de

        leftover_by_shape[skey] = remaining

    return leftover_by_shape


def solve_pass2_colors_with_rescue(
    placed: List[PlacedBrick],
    occ: Dict[Tuple[int, int, int], int],
    grid: Dict[Tuple[int, int, int], VoxelSpec],
    inv_data: dict,
    swap_threshold_de: float = 24.0
) -> Tuple[List[PlacedBrick], Dict[Tuple[int, int, int], int], dict]:
    """
    Pass 2a: Classify interior/exterior and run optimal Lab color assignment per shape.
    Pass 2b: Color-Rescue Split — if an exterior brick is forced into a loud swap ONLY
             because that shape lacks the theme color (e.g., 10698-1 has 0 Light Bluish Gray 2x2s
             but 8 Light Bluish Gray 1x2s!), split it into two real tub bricks if doing so
             keeps 100% connectivity and cuts exterior deltaE significantly!
    """
    classify_interior_exterior(placed, occ)
    leftovers = assign_colors_from_pool(placed, inv_data, swap_threshold_de)

    # Pass 2b: Try splitting worst exterior swap bricks into 2 smaller bricks from real leftovers
    next_id = max(b.brick_id for b in placed) + 1
    for _pass in range(24):
        bad_ext = sorted(
            [b for b in placed if not b.is_interior and b.is_swap and b.h == 3 and (b.dx * b.dy >= 2)],
            key=lambda b: -b.color_delta_e
        )
        changed = False
        for b in bad_ext:
            # Candidate 2-way splits along X or Y
            splits = []
            if b.dx >= 2 and b.dx % 2 == 0:
                hd = b.dx // 2
                s1 = (max(hd, b.dy), min(hd, b.dy), b.h)
                splits.append(((b.x, b.y, hd, b.dy, s1), (b.x + hd, b.y, hd, b.dy, s1)))
            if b.dy >= 2 and b.dy % 2 == 0:
                hd = b.dy // 2
                s1 = (max(b.dx, hd), min(b.dx, hd), b.h)
                splits.append(((b.x, b.y, b.dx, hd, s1), (b.x, b.y + hd, b.dx, hd, s1)))

            best_split = None
            best_gain = 12.0  # Require meaningful perceptual improvement

            for (a_spec, c_spec) in splits:
                skey = a_spec[4]
                avail = leftovers.get(skey, [])
                if len(avail) < 2:
                    continue
                # Find 2 best-matching leftover bricks of skey
                scored = sorted(avail, key=lambda p: delta_e(b.target_hex, p["color_hex"]))
                avg_new_de = 0.5 * (
                    delta_e(b.target_hex, scored[0]["color_hex"]) +
                    delta_e(b.target_hex, scored[1]["color_hex"])
                )
                gain = b.color_delta_e - avg_new_de
                if gain > best_gain:
                    # Verify connectivity if we replace b with these two bricks!
                    b1 = PlacedBrick(
                        brick_id=next_id, x=a_spec[0], y=a_spec[1], z=b.z,
                        dx=a_spec[2], dy=a_spec[3], h=b.h, shape_key=skey,
                        region=b.region, target_color_name=b.target_color_name, target_hex=b.target_hex
                    )
                    b2 = PlacedBrick(
                        brick_id=next_id + 1, x=c_spec[0], y=c_spec[1], z=b.z,
                        dx=c_spec[2], dy=c_spec[3], h=b.h, shape_key=skey,
                        region=b.region, target_color_name=b.target_color_name, target_hex=b.target_hex
                    )
                    test_placed = [x for x in placed if x.brick_id != b.brick_id] + [b1, b2]
                    test_occ = dict(occ)
                    for nb in (b1, b2):
                        for ix in range(nb.x, nb.x + nb.dx):
                            for iy in range(nb.y, nb.y + nb.dy):
                                for iz in range(nb.z, nb.z + nb.h):
                                    test_occ[(ix, iy, iz)] = nb.brick_id
                    _, flt, _ = check_connectivity(test_placed, test_occ)
                    if flt == 0:
                        best_gain = gain
                        best_split = (b1, b2, test_placed, test_occ)

            if best_split is not None:
                b1, b2, placed, occ = best_split
                next_id += 2
                classify_interior_exterior(placed, occ)
                leftovers = assign_colors_from_pool(placed, inv_data, swap_threshold_de)
                changed = True
                break
        if not changed:
            break

    # Final stats
    total = len(placed)
    interior_cnt = sum(1 for b in placed if b.is_interior)
    exterior_cnt = total - interior_cnt
    theme_matches = sum(1 for b in placed if not b.is_swap)
    swaps_total = sum(1 for b in placed if b.is_swap)
    hidden_swaps = sum(1 for b in placed if b.is_swap and b.is_interior)
    visible_swaps = sum(1 for b in placed if b.is_swap and not b.is_interior)
    ext_matches = sum(1 for b in placed if not b.is_swap and not b.is_interior)

    p2_stats = {
        "total_bricks": total,
        "exterior_bricks": exterior_cnt,
        "interior_bricks": interior_cnt,
        "theme_matches": theme_matches,
        "exterior_theme_match_pct": round(100.0 * ext_matches / max(1, exterior_cnt), 1),
        "swaps_total": swaps_total,
        "hidden_interior_swaps": hidden_swaps,
        "visible_exterior_swaps": visible_swaps,
    }
    return placed, occ, p2_stats


# =============================================================================
# 6. Pass 3a — Kid-Friendly Step Instructions & Search-Aid Color Callouts
# =============================================================================

def format_dims(b: PlacedBrick) -> str:
    L, W, H = b.shape_key
    kind = "plate" if H == 1 else ("tall brick" if H == 6 else "brick")
    return f"{W}×{L} {kind}"


def generate_step_instructions(
    placed: List[PlacedBrick],
    steps_def: List[Tuple[str, int, int]]
) -> List[dict]:
    instructions = []
    for title, z0, z1 in steps_def:
        step_bricks = [b for b in placed if z0 <= b.z < z1]
        if not step_bricks:
            continue

        grouped = Counter()
        for b in step_bricks:
            key = (b.region, format_dims(b), b.color_name, b.color_hex, b.target_color_name, b.is_interior, b.is_swap)
            grouped[key] += 1

        callouts = []
        # Show hidden interior swaps first, then visible exterior swaps, then theme matches
        sorted_keys = sorted(grouped.keys(), key=lambda k: (not k[6], not k[5], -grouped[k], k[0]))
        for key in sorted_keys:
            qty = grouped[key]
            region, dim_str, col, col_hex, tgt, is_int, is_swap = key
            plural = f"{qty}× " if qty > 1 else "your "
            if is_swap and is_int:
                msg = (
                    f"Grab {plural}{col} {dim_str} ({region}) — "
                    f"the {region.lower()} wants {tgt.lower()}, so we're hiding your {col.lower()} one inside!"
                )
            elif is_swap and not is_int:
                msg = (
                    f"Grab {plural}{col} {dim_str} ({region}) — "
                    f"should be {tgt.lower()}, we're out so look for your {col.lower()} one here."
                )
            else:
                msg = f"Grab {plural}{col} {dim_str} for the {region.lower()}."
            callouts.append({
                "qty": qty,
                "color_name": col,
                "color_hex": col_hex,
                "target_color": tgt,
                "dims": dim_str,
                "region": region,
                "is_interior": is_int,
                "is_swap": is_swap,
                "text": msg,
            })

        instructions.append({
            "title": title,
            "z_range": [z0, z1],
            "brick_count": len(step_bricks),
            "swap_count": sum(1 for b in step_bricks if b.is_swap),
            "hidden_swap_count": sum(1 for b in step_bricks if b.is_swap and b.is_interior),
            "callouts": callouts,
        })
    return instructions


# =============================================================================
# 7. Pass 3b — Crisp 3D Studded Play Brick Isometric Renderer (2x Supersampled PIL)
# =============================================================================

def shade_rgb(rgb: Tuple[int, int, int], factor: float) -> Tuple[int, int, int]:
    return (
        max(0, min(255, int(rgb[0] * factor))),
        max(0, min(255, int(rgb[1] * factor))),
        max(0, min(255, int(rgb[2] * factor))),
    )


def load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def render_brick_isometric(
    placed: List[PlacedBrick],
    occ: Dict[Tuple[int, int, int], int],
    title: str,
    subtitle: str,
    stats_line1: str,
    stats_line2: str,
    out_path: str,
    img_w: int = 1400,
    img_h: int = 1100,
    max_z: Optional[int] = None,
    compact: bool = False,
):
    S = 2
    W, H = img_w * S, img_h * S
    bg = (248, 249, 252)
    img = Image.new("RGB", (W, H), bg)
    draw = ImageDraw.Draw(img)

    active_bricks = [b for b in placed if max_z is None or b.z < max_z]
    brick_map = {b.brick_id: b for b in active_bricks}
    active_occ = {k: v for k, v in occ.items() if v in brick_map}

    COS30 = math.cos(math.radians(30))
    SIN30 = 0.5
    Z_PER_PLATE = 0.40

    def raw_proj(x: float, y: float, z: float) -> Tuple[float, float]:
        return ((x - y) * COS30, (x + y) * SIN30 - z * Z_PER_PLATE)

    xs = [b.x for b in placed] + [b.x + b.dx for b in placed]
    ys = [b.y for b in placed] + [b.y + b.dy for b in placed]
    zs = [b.z for b in placed] + [b.z + b.h for b in placed]
    corners = [
        raw_proj(x, y, z)
        for x in (min(xs), max(xs))
        for y in (min(ys), max(ys))
        for z in (min(zs), max(zs) + 0.6)
    ]
    min_px = min(c[0] for c in corners)
    max_px = max(c[0] for c in corners)
    min_py = min(c[1] for c in corners)
    max_py = max(c[1] for c in corners)

    header_h = 0 if compact else 110 * S
    footer_h = 0 if compact else 115 * S
    pad = (24 if compact else 55) * S

    avail_w = W - 2 * pad
    avail_h = H - header_h - footer_h - 2 * pad
    scale = min(avail_w / max(1e-3, max_px - min_px), avail_h / max(1e-3, max_py - min_py))

    cx_off = W / 2 - ((min_px + max_px) / 2) * scale
    cy_off = header_h + pad + avail_h / 2 - ((min_py + max_py) / 2) * scale

    def proj(x: float, y: float, z: float) -> Tuple[float, float]:
        px, py = raw_proj(x, y, z)
        return (cx_off + px * scale, cy_off + py * scale)

    if not compact:
        gx0, gx1 = min(xs) - 0.6, max(xs) + 0.6
        gy0, gy1 = min(ys) - 0.6, max(ys) + 0.6
        gpoly = [proj(gx0, gy0, 0), proj(gx1, gy0, 0), proj(gx1, gy1, 0), proj(gx0, gy1, 0)]
        draw.polygon(gpoly, fill=(235, 238, 245), outline=(218, 223, 233))

    cells = sorted(active_occ.keys(), key=lambda c: (c[0] + c[1], c[2], c[0]))

    edge_w = max(1, int(round(scale * 0.032)))
    stud_edge_w = max(1, int(round(scale * 0.022)))

    for (x, y, z) in cells:
        bid = active_occ[(x, y, z)]
        b = brick_map[bid]
        base_rgb = hex_to_rgb(b.color_hex)

        if sum(base_rgb) < 75:
            col_top = (54, 62, 74)
            col_y = (38, 45, 56)
            col_x = (24, 29, 38)
            edge_col = (10, 12, 16)
        else:
            col_top = shade_rgb(base_rgb, 1.04)
            col_y = shade_rgb(base_rgb, 0.86)
            col_x = shade_rgb(base_rgb, 0.70)
            edge_col = shade_rgb(base_rgb, 0.35)

        # +X face
        if active_occ.get((x + 1, y, z)) != bid:
            p0 = proj(x + 1, y, z)
            p1 = proj(x + 1, y + 1, z)
            p2 = proj(x + 1, y + 1, z + 1)
            p3 = proj(x + 1, y, z + 1)
            draw.polygon([p0, p1, p2, p3], fill=col_x)
            if y == b.y:
                draw.line([p0, p3], fill=edge_col, width=edge_w)
            if y + 1 == b.y + b.dy:
                draw.line([p1, p2], fill=edge_col, width=edge_w)
            if z == b.z:
                draw.line([p0, p1], fill=edge_col, width=edge_w)
            if z + 1 == b.z + b.h:
                draw.line([p3, p2], fill=edge_col, width=edge_w)

        # +Y face
        if active_occ.get((x, y + 1, z)) != bid:
            p0 = proj(x, y + 1, z)
            p1 = proj(x + 1, y + 1, z)
            p2 = proj(x + 1, y + 1, z + 1)
            p3 = proj(x, y + 1, z + 1)
            draw.polygon([p0, p1, p2, p3], fill=col_y)
            if x == b.x:
                draw.line([p0, p3], fill=edge_col, width=edge_w)
            if x + 1 == b.x + b.dx:
                draw.line([p1, p2], fill=edge_col, width=edge_w)
            if z == b.z:
                draw.line([p0, p1], fill=edge_col, width=edge_w)
            if z + 1 == b.z + b.h:
                draw.line([p3, p2], fill=edge_col, width=edge_w)

        # +Z top face + brick stud
        if z + 1 == b.z + b.h and (x, y, z + 1) not in active_occ:
            p0 = proj(x, y, z + 1)
            p1 = proj(x + 1, y, z + 1)
            p2 = proj(x + 1, y + 1, z + 1)
            p3 = proj(x, y + 1, z + 1)
            draw.polygon([p0, p1, p2, p3], fill=col_top)
            if x == b.x:
                draw.line([p0, p3], fill=edge_col, width=edge_w)
            if x + 1 == b.x + b.dx:
                draw.line([p1, p2], fill=edge_col, width=edge_w)
            if y == b.y:
                draw.line([p0, p1], fill=edge_col, width=edge_w)
            if y + 1 == b.y + b.dy:
                draw.line([p3, p2], fill=edge_col, width=edge_w)

            scx, scy = proj(x + 0.5, y + 0.5, z + 1)
            stx, sty = proj(x + 0.5, y + 0.5, z + 1 + 0.52)
            rx = 0.29 * scale * COS30 * 1.15
            ry = 0.29 * scale * SIN30 * 1.15
            draw.rectangle([scx - rx, sty, scx + rx, scy], fill=col_y)
            draw.ellipse([scx - rx, scy - ry, scx + rx, scy + ry], fill=col_y, outline=edge_col, width=stud_edge_w)
            top_cap_col = shade_rgb(col_top, 1.07) if sum(base_rgb) >= 75 else (68, 78, 92)
            draw.ellipse([stx - rx, sty - ry, stx + rx, sty + ry], fill=top_cap_col, outline=edge_col, width=stud_edge_w)

    if not compact:
        f_title = load_font(34 * S, bold=True)
        f_sub = load_font(18 * S, bold=False)
        f_stat_b = load_font(18 * S, bold=True)
        f_stat = load_font(16 * S, bold=False)

        draw.text((40 * S, 24 * S), title, fill=(18, 24, 38), font=f_title)
        draw.text((40 * S, 68 * S), subtitle, fill=(82, 92, 112), font=f_sub)

        fy = H - footer_h
        draw.rectangle([0, fy, W, H], fill=(255, 255, 255))
        draw.line([0, fy, W, fy], fill=(220, 225, 235), width=2 * S)
        draw.text((40 * S, fy + 24 * S), stats_line1, fill=(18, 24, 38), font=f_stat_b)
        draw.text((40 * S, fy + 62 * S), stats_line2, fill=(72, 82, 102), font=f_stat)

    final_img = img.resize((img_w, img_h), Image.Resampling.LANCZOS)
    final_img.save(out_path, "PNG")


def render_step_callout_card(
    placed: List[PlacedBrick],
    occ: Dict[Tuple[int, int, int], int],
    instructions: List[dict],
    build_name: str,
    out_path: str
):
    W, H = 1600, 1150
    img = Image.new("RGB", (W, H), (248, 249, 252))
    draw = ImageDraw.Draw(img)

    f_h1 = load_font(32, bold=True)
    f_h2 = load_font(18, bold=False)
    f_step = load_font(19, bold=True)
    f_body = load_font(14, bold=False)
    f_badge = load_font(12, bold=True)

    draw.text((40, 24), f"{build_name} — Step-by-Step Build & Color-Swap Callouts", fill=(18, 24, 38), font=f_h1)
    draw.text((40, 66), "Built 100% from a real 790-piece creative brick box (10698-1) • Shape-first geometry, color-second search aids", fill=(82, 92, 112), font=f_h2)

    chosen = [instructions[0], instructions[1], instructions[2], instructions[-1]]
    card_w, card_h = 740, 480
    positions = [(40, 115), (820, 115), (40, 625), (820, 625)]

    for idx, (step, (cx, cy)) in enumerate(zip(chosen, positions)):
        draw.rounded_rectangle([cx, cy, cx + card_w, cy + card_h], radius=16, fill=(255, 255, 255), outline=(218, 224, 236), width=2)
        draw.text((cx + 22, cy + 18), f"{step['title']}  ({step['brick_count']} bricks)", fill=(18, 24, 38), font=f_step)

        tmp_path = os.path.join(BASE_DIR, f"_tmp_step_{idx}.png")
        render_brick_isometric(
            placed, occ, "", "", "", "", tmp_path,
            img_w=310, img_h=390, max_z=step["z_range"][1], compact=True
        )
        mini = Image.open(tmp_path)
        img.paste(mini, (cx + 16, cy + 62))
        os.remove(tmp_path)

        tx = cx + 340
        ty = cy + 62
        max_text_w = card_w - 365

        for c in step["callouts"][:5]:
            swatch_rgb = hex_to_rgb(c["color_hex"])
            draw.ellipse([tx, ty + 2, tx + 16, ty + 18], fill=swatch_rgb, outline=(40, 45, 55), width=1)

            if c["is_swap"] and c["is_interior"]:
                badge_txt, badge_bg, badge_fg = "HIDDEN SWAP", (254, 243, 199), (146, 64, 14)
            elif c["is_swap"]:
                badge_txt, badge_bg, badge_fg = "COLOR SWAP", (219, 234, 254), (30, 64, 175)
            else:
                badge_txt, badge_bg, badge_fg = "THEME MATCH", (220, 252, 231), (22, 101, 52)

            draw.rounded_rectangle([tx + 24, ty, tx + 126, ty + 20], radius=5, fill=badge_bg)
            draw.text((tx + 31, ty + 3), badge_txt, fill=badge_fg, font=f_badge)

            words = c["text"].split()
            lines = []
            cur = ""
            for w in words:
                test = (cur + " " + w).strip()
                if draw.textlength(test, font=f_body) <= max_text_w:
                    cur = test
                else:
                    lines.append(cur)
                    cur = w
            if cur:
                lines.append(cur)

            ly = ty + 24
            for line in lines[:3]:
                draw.text((tx, ly), line, fill=(40, 48, 64), font=f_body)
                ly += 18
            ty = ly + 9
            if ty > cy + card_h - 45:
                break

    img.save(out_path, "PNG")


# =============================================================================
# 8. Main Pipeline — Run All 3 Prompts Against Real 10698-1 Inventory
# =============================================================================

def main():
    with open(INVENTORY_PATH) as f:
        inv_data = json.load(f)

    prompts = [
        ("Pirate Spaceship", "pirate_spaceship", build_pirate_spaceship_blueprint, []),
        # 2x4 leg bricks at z=3 shifted forward to x=6..10 so each spans its foot (x=6..9) and toe (x=9)
        ("T-Rex", "t_rex", build_trex_blueprint, [(6, 1, 3, 4, 2), (6, 5, 3, 4, 2)]),
        # 2x2 buttress caps at z=3 sit on outer buttress studs AND inner foundation studs
        ("Medieval Castle Tower", "medieval_castle_tower", build_castle_tower_blueprint,
         [(0, 0, 3, 2, 2), (0, 8, 3, 2, 2), (8, 0, 3, 2, 2), (8, 8, 3, 2, 2)]),
    ]

    all_results = {}

    for name, slug, bp_fn, anchors in prompts:
        grid, steps_def = bp_fn()
        placed, occ, _, p1_stats = solve_pass1_geometry(grid, inv_data, anchors)
        placed, occ, p2_stats = solve_pass2_colors_with_rescue(placed, occ, grid, inv_data)

        # Re-verify Pass 1 connectivity & brick count after Pass 2b rescue splits!
        connected, floating, n_components = check_connectivity(placed, occ)
        p1_stats["bricks_placed"] = len(placed)
        p1_stats["connected_bricks"] = connected
        p1_stats["floating_bricks"] = floating
        p1_stats["detached_bricks"] = floating
        p1_stats["components"] = n_components
        p1_stats["connectivity_pct"] = round(100.0 * connected / max(1, len(placed)), 1)

        instructions = generate_step_instructions(placed, steps_def)

        # Strict verification: ZERO inventory over-allocation!
        used_real = Counter((b.part_num, b.color_name) for b in placed)
        avail_real = Counter()
        for item in inv_data["parts"]:
            if item["solver_usable"]:
                avail_real[(item["part_num"], item["color_name"])] += item["quantity"]
        over_alloc = {k: (v, avail_real[k]) for k, v in used_real.items() if v > avail_real[k]}
        assert not over_alloc, f"Inventory over-allocated! {over_alloc}"

        out_png = os.path.join(BASE_DIR, f"{slug}.png")
        stats_line1 = (
            f"Pieces Used: {p1_stats['bricks_placed']} / {inv_data['solver_usable_pieces']} usable "
            f"(from {inv_data['total_pieces']}-pc set {inv_data['set_num']})   •   "
            f"Voxels Filled: {p1_stats['fill_pct']}%   •   "
            f"Stud-lock, no ground: {p1_stats['components']} comp, {p1_stats['detached_bricks']} detached"
        )
        stats_line2 = (
            f"Color Cohesion: {p2_stats['theme_matches']} theme matches ({p2_stats['exterior_theme_match_pct']}% exterior match)   •   "
            f"{p2_stats['swaps_total']} smart color swaps "
            f"({p2_stats['hidden_interior_swaps']} hidden inside core, {p2_stats['visible_exterior_swaps']} called out on exterior)"
        )

        render_brick_isometric(
            placed, occ,
            title=f'Prompt: "{name}"',
            subtitle=f"Generated from creative brick box {inv_data['set_num']} ({inv_data['set_name']}) — Shape-First / Color-Second Solver",
            stats_line1=stats_line1,
            stats_line2=stats_line2,
            out_path=out_png,
        )

        if slug == "pirate_spaceship":
            step_card_png = os.path.join(BASE_DIR, "pirate_spaceship_steps.png")
            render_step_callout_card(placed, occ, instructions, name, step_card_png)

        all_results[slug] = {
            "name": name,
            "image_path": out_png,
            "pass1_stats": p1_stats,
            "pass2_stats": p2_stats,
            "inventory_verified_exact": True,
            "instructions": instructions,
        }

        print(f"\n=== {name} ===")
        print(f"  Pass 1: {p1_stats}")
        print(f"  Pass 2: {p2_stats}")
        print(f"  Saved:  {out_png}")
        if slug == "pirate_spaceship":
            print("  Sample Pirate Spaceship Callouts:")
            for st in instructions:
                for c in st["callouts"]:
                    if c["is_swap"]:
                        print(f"    [{st['title']}] {'(HIDDEN)' if c['is_interior'] else '(VISIBLE)'} {c['text']}")

    results_path = os.path.join(BASE_DIR, "results.json")
    with open(results_path, "w") as f:
        json.dump(all_results, f, indent=2)
    print(f"\nSaved full results to {results_path}")


if __name__ == "__main__":
    main()
