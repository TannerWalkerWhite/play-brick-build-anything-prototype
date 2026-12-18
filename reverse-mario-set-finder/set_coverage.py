#!/usr/bin/env python3
import csv
import gzip
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(__file__).resolve().parent.parent / "data"  # Rebrickable bulk CSVs (see README)

with open(OUT_DIR / "bom.json") as f:
    bom_data = json.load(f)

bom_exact = Counter()
bom_shape = Counter()
for item in bom_data["items"]:
    bom_exact[(item["part_num"], item["color_id"])] = item["quantity"]
    bom_shape[item["part_num"]] += item["quantity"]

total_needed = sum(bom_exact.values())
needed_parts = set(bom_shape.keys())

sets_meta = {}
with gzip.open(DATA_DIR / "sets.csv.gz", "rt", encoding="utf-8") as f:
    for r in csv.DictReader(f):
        sets_meta[r["set_num"]] = {
            "set_num": r["set_num"],
            "name": r["name"],
            "year": int(r["year"]),
            "theme_id": int(r["theme_id"]),
            "num_parts": int(r["num_parts"]),
        }

latest_inv = {}
with gzip.open(DATA_DIR / "inventories.csv.gz", "rt", encoding="utf-8") as f:
    for r in csv.DictReader(f):
        sn = r["set_num"]
        if sn not in sets_meta:
            continue
        ver = int(r["version"])
        inv_id = int(r["id"])
        if sn not in latest_inv or ver > latest_inv[sn][0]:
            latest_inv[sn] = (ver, inv_id)

inv_to_set = {inv_id: sn for sn, (_, inv_id) in latest_inv.items()}

set_exact = defaultdict(Counter)
set_shape = defaultdict(Counter)
with gzip.open(DATA_DIR / "inventory_parts.csv.gz", "rt", encoding="utf-8") as f:
    for r in csv.DictReader(f):
        if r["is_spare"] == "t":
            continue
        inv_id = int(r["inventory_id"])
        sn = inv_to_set.get(inv_id)
        if sn is None:
            continue
        pnum = r["part_num"]
        if pnum not in needed_parts:
            continue
        qty = int(r["quantity"])
        cid = int(r["color_id"])
        set_shape[sn][pnum] += qty
        if (pnum, cid) in bom_exact:
            set_exact[sn][(pnum, cid)] += qty

def is_consumer_retail(sn, min_year=2020, max_year=2026, max_parts=5000):
    m = sets_meta[sn]
    if not (min_year <= m["year"] <= max_year):
        return False
    if m["num_parts"] < 50 or m["num_parts"] > max_parts:
        return False
    # Standard retail set numbers are 4-5 digits + "-1" (exclude Serious Play 2000xxx, employee gifts 4002xxx, promos 500xxxx/655xxxx, BrickLink 9100xxx, non-numeric)
    if not re.match(r"^\d{4,5}-1$", sn):
        return False
    num = int(sn.split("-")[0])
    if num >= 90000:
        return False
    name_l = m["name"].lower()
    if any(bad in name_l for bad in ["value pack", "bundle", "collection", "super pack", "2 in 1", "3-in-1 gift", "gift set"]):
        return False
    return True

recent_sets = [sn for sn in set_exact if is_consumer_retail(sn, 2020, 2026, 5000)]

def gain_against(rem, stock):
    return sum(min(rem[k], q) for k, q in stock.items() if rem[k] > 0)

single_ranked = []
for sn in recent_sets:
    cov = gain_against(bom_exact, set_exact[sn])
    if cov > 0:
        m = sets_meta[sn]
        single_ranked.append({
            "set_num": sn,
            "name": m["name"],
            "year": m["year"],
            "num_parts": m["num_parts"],
            "exact_covered": cov,
            "exact_pct": round(cov * 100.0 / total_needed, 2),
            "efficiency_pct": round(cov * 100.0 / max(1, m["num_parts"]), 2),
            "shape_covered": gain_against(bom_shape, set_shape[sn]),
            "shape_pct": round(gain_against(bom_shape, set_shape[sn]) * 100.0 / total_needed, 2),
        })
single_ranked.sort(key=lambda x: (-x["exact_covered"], -x["efficiency_pct"]))

print("=== TOP 12 CONSUMER RETAIL SETS (2020-2026, <=5000 pcs) BY EXACT MARIO COVERAGE ===")
for r in single_ranked[:12]:
    print(f"  {r['set_num']:8s} ({r['year']}) {r['name'][:40]:40s} | {r['num_parts']:4d} pcs | exact: {r['exact_covered']:3d} ({r['exact_pct']:5.2f}%) | eff: {r['efficiency_pct']:5.1f}% | shape-only: {r['shape_covered']:3d} ({r['shape_pct']:4.1f}%)")

def run_greedy(candidates, bom_target, stock_map, allow_multi=False, max_steps=120, score_mode="raw"):
    rem = Counter(bom_target)
    used = set()
    picks = []
    cum_cov = 0
    cum_parts = 0
    for step in range(max_steps):
        best = None
        best_score = -1
        for sn in candidates:
            if not allow_multi and sn in used:
                continue
            g = gain_against(rem, stock_map[sn])
            if g <= 0:
                continue
            npcs = max(1, sets_meta[sn]["num_parts"])
            if score_mode == "raw":
                sc = (g, g / npcs)
            else:
                sc = (g / (npcs ** 0.35), g)
            if best is None or sc > best_score:
                best_score = sc
                best = (sn, g)
        if best is None:
            break
        sn, g = best
        if not allow_multi:
            used.add(sn)
        for k, q in stock_map[sn].items():
            if rem[k] > 0:
                rem[k] -= min(rem[k], q)
        cum_cov += g
        cum_parts += sets_meta[sn]["num_parts"]
        picks.append({
            "step": step + 1,
            "set_num": sn,
            "name": sets_meta[sn]["name"],
            "year": sets_meta[sn]["year"],
            "num_parts": sets_meta[sn]["num_parts"],
            "added": g,
            "cum_covered": cum_cov,
            "cum_pct": round(cum_cov * 100.0 / sum(bom_target.values()), 2),
            "cum_parts_bought": cum_parts,
            "extra_leftover": cum_parts - cum_cov,
        })
        if sum(rem.values()) == 0:
            break
    return picks, rem

unique_picks, _ = run_greedy(recent_sets, bom_exact, set_exact, allow_multi=False, max_steps=30, score_mode="raw")
print("\n=== GREEDY SET COVER: 1 COPY PER RETAIL SET (2020-2026) — TOP 10 ===")
for p in unique_picks[:10]:
    print(f"  #{p['step']:2d} {p['set_num']:8s} ({p['year']}) {p['name'][:36]:36s} | +{p['added']:3d} -> {p['cum_covered']:4d}/{total_needed} ({p['cum_pct']:5.1f}%) | bought {p['cum_parts_bought']:5d} pcs ({p['extra_leftover']:5d} extra)")

multi_raw, _ = run_greedy(recent_sets, bom_exact, set_exact, allow_multi=True, max_steps=120, score_mode="raw")
multi_bal, _ = run_greedy(recent_sets, bom_exact, set_exact, allow_multi=True, max_steps=120, score_mode="balanced")

def summarize_multi(label, picks):
    print(f"\n=== GREEDY MULTI-COPY RETAIL ({label}, 2020-2026) ===")
    hit = set()
    for p in picks:
        for m in [50, 80, 95, 100]:
            if m not in hit and p["cum_pct"] >= m:
                hit.add(m)
                counts = Counter(x["set_num"] for x in picks[:p["step"]])
                summary = ", ".join(f"{c}x {sn} ({sets_meta[sn]['name'][:28]})" for sn, c in counts.most_common())
                print(f"  >= {m:3d}% at {p['step']:2d} boxes: {p['cum_covered']}/{total_needed} ({p['cum_pct']}%) | bought {p['cum_parts_bought']:,} pcs ({p['extra_leftover']:,} leftover)")
                print(f"       Boxes: {summary}")

summarize_multi("MAX COVERAGE", multi_raw)
summarize_multi("BALANCED EFFICIENCY", multi_bal)

# Also check the pure 11030-1 ("Lots of Bricks") multi-box test!
classic_sn = "11030-1"
rem_c = Counter(bom_exact)
for n in [1, 2, 3, 5, 10, 15, 20]:
    cov = sum(min(bom_exact[k], set_exact[classic_sn][k] * n) for k in bom_exact)
    print(f"  {n:2d}x 11030-1 Lots of Bricks ({n*1000:,} pcs bought): {cov}/{total_needed} ({cov*100/total_needed:.1f}% exact)")

# Bonus: Shape-only multi-copy retail
shape_picks, _ = run_greedy(recent_sets, bom_shape, set_shape, allow_multi=True, max_steps=20, score_mode="raw")
print("\n=== BONUS: SHAPE-ONLY RETAIL COVERAGE (ignoring color, 2020-2026) ===")
for m in [50, 80, 100]:
    for p in shape_picks:
        if p["cum_pct"] >= m:
            counts = Counter(x["set_num"] for x in shape_picks[:p["step"]])
            summary = ", ".join(f"{c}x {sn} ({sets_meta[sn]['name'][:28]})" for sn, c in counts.most_common())
            print(f"  >= {m:3d}% at {p['step']:2d} boxes: {p['cum_covered']}/{total_needed} ({p['cum_pct']}%) | bought {p['cum_parts_bought']:,} pcs | {summary}")
            break

out = {
    "total_needed": total_needed,
    "top_single_recent": single_ranked[:15],
    "unique_greedy_recent": unique_picks[:15],
    "multi_greedy_raw_recent": multi_raw,
    "multi_greedy_balanced_recent": multi_bal,
    "shape_only_multi_recent": shape_picks[:15],
}
with open(OUT_DIR / "set_coverage.json", "w") as f:
    json.dump(out, f, indent=2)
print("\nUpdated set_coverage.json.")
