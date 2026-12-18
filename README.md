# Play Brick "Build Anything" Prototype

A one-morning product and engineering spike (December 18, 2026) into AI-assisted building with interlocking play bricks. It starts with a question about photographing a kid's loose brick bin, goes through a working 3D brick solver and a set-coverage analysis run on real Rebrickable data, and ends with a decision not to pursue it as a business.

**TL;DR:** The scanning part of the idea was already solved by other products, and it turned out not to matter much anyway. The interesting half was generating a custom build from whatever bricks a kid actually owns, so I built that: a **shape-first, color-second** solver that only uses pieces from a real tub inventory, plus a reverse tool that takes a target sculpture, produces its bill of materials, and works out which retail sets would supply the parts. Both work. The market around them is crowded and hard for an indie to make money in, so I stopped here and kept the code.

![2-foot 8-bit play-brick Mario](assets/mario_2ft_render.png)

---

## 1. The Starting Idea

The question was simple: is there an app where you photograph your kid's whole play-brick collection and see what they can build with it? The version I had in mind went a step further. A parent catalogs the loose bin once, by photo or by video, and then the kid asks for anything ("build me a pirate spaceship") and gets step-by-step instructions that use **only the bricks they own**.

Two observations shaped the early thinking:

- **The catalog is finite.** Every standard interlocking play-brick part has a mold ID, and Rebrickable, BrickLink and the open LDraw library already map them. A recognizer doesn't have to understand shapes from scratch; it only has to match against a known list. A few hundred common bricks and plates cover most of a typical kid's bin.
- **Shape and color are separate problems.** If the design calls for a black 2×4 and the bin only has a green one, the build can still work. Put the green brick where it won't be seen if possible, and if it will be seen, tell the kid plainly which piece to grab. Color then doubles as a search aid.

## 2. Competitive Landscape We Found

| Product | What it already does | What it meant for us |
|---|---|---|
| **Brickit** (iOS/Android) | A third-party brick-scanning app for overhead photos of loose brick piles, catalog build suggestions, highlights each piece in your photo, and batch "Pockets" for building a bigger inventory over several scans. | The photo-cataloging front door is already built and polished. |
| **Rebrickable** | Free inventory from set numbers, plus a huge library of alternate builds (MOCs) from the parts you own. | Bulk inventory without any camera, and an existing library of "what can I build" answers. |
| **Brickognize** | A third-party multi-view brick part recognition API. | Personal/non-commercial use only. Shipping a product would mean training our own classifier, most likely an embedding model on synthetic Blender renders of LDraw parts mixed with real phone photos. |
| **Kids' virtual brick games** | Existing kids' digital brick games from major brick brands and studios. | The young-kids digital building market is already covered by established players. |

## 3. How We Iterated (3 Pivots in One Morning)

### Iteration A: Motion-pour cataloging (killed quickly)

The idea was to pour the bin out and film it, using the phone's high frame rate so each brick could be picked out of individual frames. A straight dump fails because bricks clump and hide each other in mid-air, and 240 fps indoors is dark and blurry. The better variant was a slow pour down a tilted, parchment-lined baking sheet filmed from above at 60 fps. Bricks spread out and tumble as they slide, so tracking one across frames shows it from several angles and counts it once.

I dropped it on throughput. At roughly 30–60 bricks a minute, a 1,000-piece bin still takes 20–35 minutes, plus setting up the sheet. That is no easier for a parent than spreading the bricks on the table and taking a few overhead photos. The scanning method wasn't the product.

### Iteration B: Forward "build anything" solver (`forward-tub-solver/`)

So the focus moved to the real gap: generating a custom build from an existing inventory.

**Test inventory.** Everything was solved strictly against the real Rebrickable inventory for **a real 790-piece classic creative brick box (`10698-1`)**: 790 pieces in 33 colors, of which 460 are structural bricks and plates the solver can use.

**How it works.**
1. **Shape first.** Fill the target model's voxel shape with real bricks and plates from the inventory, ignoring color.
2. **Color second.** Assign the closest available theme color to each brick. Off-color bricks go to interior positions where they can be hidden.
3. **Callouts.** Any color swap a kid will actually see becomes a plain instruction, for example: *"Grab your Dark Green 2×4 brick — should be black, we're out so look for your dark green one here."* Hidden swaps say so too: *"Grab 2× Lime 2×3 brick — the main hull wants black, so we're hiding your lime one inside!"*

**Bug caught in review.** The first connectivity check started its search from every brick at `z == 0`, which treated the table like a glued baseplate. Two tan 1×2 toes on the T-Rex were sitting on the table without being stud-locked to anything, and the check passed them. The fix was to pretend there is no ground plane: the whole model has to be **one stud-locked component with 0 detached pieces**, or something would fall off if you picked it up. Rerunning with that rule also exposed 8 detached corner-buttress bricks on the castle. Both builds were repaired (the toes bridged into the legs, stepped caps locking the buttresses), which is why the T-Rex and castle have a couple more pieces than the first run.

**Verified results** (after the fix, strict stud-lock with no ground plane):

| Prompt | Pieces | Exterior theme-color match | Color swaps | Connectivity |
|---|---|---|---|---|
| Pirate Spaceship | 71 | 74.2% | 25 (9 hidden inside, 16 called out) | 1 component, 0 detached |
| T-Rex | 40 | 47.5% | 21 (all visible, called out) | 1 component, 0 detached |
| Medieval Castle Tower | 103 | 46.9% | 58 (7 hidden inside, 51 called out) | 1 component, 0 detached |

Every build uses only parts and quantities from the 10698-1 inventory.

![Pirate Spaceship](assets/pirate_spaceship.png)

![Pirate Spaceship step-by-step color-swap callouts](assets/pirate_spaceship_steps.png)

![T-Rex](assets/t_rex.png)

![Medieval Castle Tower](assets/medieval_castle_tower.png)

The honest read on these: the pirate ship holds together visually, but the T-Rex and castle show how hard color gets with one mixed tub. Under half of their exterior bricks match the theme, and the castle ends up with pink battlements. Color-swap callouts make that workable, but they don't make it pretty.

### Iteration C: Reverse flow, target sculpture to set finder (`reverse-mario-set-finder/`)

Then the workflow got flipped. Instead of asking "what can I build with this tub?", ask **"I want to build this. What do I need, and which sets would get me the pieces?"**

The target was a **2-foot-tall 8-bit Mario**, built from the classic 16×12 sprite scaled to 5 studs wide and 4 bricks tall per pixel, with running-bond offsets so the layers interlock:

- **24.2" tall × 18.9" wide × 1.26" deep** (64 bricks × 60 studs × 4 studs)
- **1,602 standard bricks**, 1 stud-locked component, 0 detached, no ground plane
- Only **4 molds** (2×4 `3001`, 2×3 `3002`, 2×2 `3003`, 1×4 `3010`) in **6 colors** (Tan 468, Red 405, Blue 346, Reddish Brown 327, Black 28, Yellow 28), which makes **24 BOM lots**
- Every part/color pair was checked against real Rebrickable inventory data to confirm that part/color combination is a real, catalogued brick

`set_coverage.py` then runs a greedy set-cover against Rebrickable's retail sets from 2020–2026.

| Way to get the 1,602 bricks | Coverage | Leftovers |
|---|---|---|
| Best single set: `11030-1` Lots of Bricks (1,000 pcs) | **6.2%** (100 bricks) | 900 |
| Top 10 distinct retail sets | **36.7%** (588 bricks) | 16,078 extra pieces (96.5% of what you bought) |
| Retail sets to reach 100% exact color | 48 boxes, 97,439 pieces | 98.4% extra |
| Shape-only, allowing color swaps: 3× `11030` + 1× `11045` | **88.3%** (1,414 bricks) | 2,406 extra |
| Bulk brick marketplaces (BrickLink / direct pick-a-brick), uploading the 24-lot BOM | **100%** | none |

The takeaway: buying retail sets to hit exact colors on a big sculpture is a bad deal. Ordering the short BOM directly is the sensible path for exact colors, and loose Classic boxes only make sense if color swaps are acceptable.

![Mario BOM and set coverage](assets/mario_2ft_bom_and_sets.png)

## 4. Why We Killed It

- Kids' consumer apps are saturated and hard to monetize. Parents are tired of subscriptions, and the App Store's kids category has strict rules.
- The big brick brands' own apps and established tools (Brickit, Rebrickable, BrickLink) already cover scanning, inventory and build ideas, and the major brands protect their IP closely.
- The engineering was fun and the prototypes work, but there was no clear way for an indie product to make money that justified months of work.

What I'd keep from it: the shape-first/color-second split, the strict no-ground-plane connectivity rule, and the set-coverage math. All three carry over to any "build X from what you have" problem.

## 5. Repo Contents & How to Run

```
.
├── README.md
├── assets/                      # renders used above
├── forward-tub-solver/
│   ├── solver.py                # shape-first / color-second solver + isometric renderer + step cards
│   ├── inventory.json           # parsed Rebrickable inventory for the 10698-1 creative brick box
│   └── results.json             # per-build stats and step callouts
└── reverse-mario-set-finder/
    ├── build_mario.py           # builds the 2-ft Mario, checks connectivity, writes the BOM
    ├── set_coverage.py          # greedy retail set-cover against Rebrickable 2020–2026 sets
    ├── render_mario.py          # renders the Mario image and the BOM/coverage card
    ├── bom.csv / bom.json       # 24-lot bill of materials
    ├── model.json               # every placed brick (position, part, color)
    └── set_coverage.json        # set-coverage results
```

```bash
pip install pillow   # only dependency beyond the Python 3 standard library

# Forward solver: regenerates the three builds, renders and results.json
python3 forward-tub-solver/solver.py

# Reverse Mario: re-renders from the committed model/BOM/coverage files (no downloads needed)
python3 reverse-mario-set-finder/render_mario.py
```

`build_mario.py` and `set_coverage.py` read Rebrickable's bulk CSV downloads, which aren't committed because they're large. To rerun those two, download `sets.csv.gz`, `inventories.csv.gz`, `inventory_parts.csv.gz`, `parts.csv.gz` and `colors.csv.gz` from [Rebrickable downloads](https://rebrickable.com/downloads/), put them in `data/` at the repo root, then run:

```bash
python3 reverse-mario-set-finder/build_mario.py
python3 reverse-mario-set-finder/set_coverage.py
```

The committed `bom.*`, `model.json` and `set_coverage.json` are the outputs of those runs.

Part and set data comes from the public interlocking-brick catalog data published by [Rebrickable](https://rebrickable.com/downloads/). This project is not affiliated with, sponsored by, or endorsed by any brick manufacturer.
