# Plan 09: Modern 10'-Ceiling Flat-Slope Loft (40' x 28')

- **Difficulty Tier:** Moderate
- **Reference Archive:** `09_modern_flat_roof_loft.esk`
- **Target Living/Footprint Area:** ~1,120 sq ft
- **Stories / Levels:** 1
- **Roof System:** 1/12 Standing-Seam Metal Low-Slope Roof (24" overhangs)
- **Object Counts:** 6 walls | 3 rooms | 3 doors | 4 windows | 16 fixtures | 0 stairs | 1 roofs

## Features Exercised
- 10' (120") ceiling height + 84" double entry door + 60" picture windows
- Multi-layer organization (separate Furniture layer for visibility/lock toggles)
- Tall pantry, wall oven, drop-in cooktop, range hood & 1/12 metal roof

## Step-by-Step Manual Drawing Instructions

> **Coordinate & Unit Tip:** All dimensions below are in **feet and inches**. Start a **New Project** (`Ctrl+N`), verify **Snap** is enabled, and use the length-entry dialog (`L` while drawing a wall) or ruler readouts to hit exact spans.

### Phase 1: 10' Walls & Layers
1. Set Level 1 height to 10' 0" (120"). Draw a 40' 0" x 28' 0" exterior loop with Stucco finish.
2. Add a second layer 'Level 1 — Furniture' in the Layers Panel.

### Phase 2: Loft Layout & Appliances
1. Partition East side at x = 26' 0" and y = 16' 0" for Primary Bedroom and Primary Bath.
2. Place a 60" x 84" Double Entry Door on the South wall, a 36" x 36" kitchen casement window centered over the sink, and Picture Windows along the open North/West loft walls.
3. Assemble the modern kitchen run (tall pantry, fridge, sink base, dishwasher, cooktop base + range hood, wall oven) and 72" island.
4. Switch to 'Level 1 — Furniture' to place the living room sofa/coffee table, TV console along the solid East loft divider wall, and king bed.

### Phase 3: Low-Slope Metal Roof
1. Mark all 4 exterior walls as Eave and generate a 1/12 Metal roof with 24" overhangs.

## Exact Reference Geometry Schedule

### Rooms
| Room # | Name | Level | Type | Floor Pattern | Area (sq ft) |
| :--- | :--- | :--- | :--- | :--- | ---: |
| 101 | Open Loft & Kitchen | Level 1 | living | concrete | 728.0 |
| 102 | Primary Bedroom | Level 1 | bedroom | wood_plank | 224.0 |
| 103 | Primary Bath | Level 1 | bathroom | tile_grid | 168.0 |

### Walls
| # | Level | Kind | Start | End | Thick | Height | Notes |
| ---: | :--- | :--- | :--- | :--- | ---: | ---: | :--- |
| 1 | Level 1 | Exterior | (0' 0.0", 0' 0.0") | (40' 0.0", 0' 0.0") | 6.0" | 10' 0.0" | Footer, Stucco |
| 2 | Level 1 | Exterior | (40' 0.0", 0' 0.0") | (40' 0.0", 28' 0.0") | 6.0" | 10' 0.0" | Footer, Stucco |
| 3 | Level 1 | Exterior | (40' 0.0", 28' 0.0") | (0' 0.0", 28' 0.0") | 6.0" | 10' 0.0" | Footer, Stucco |
| 4 | Level 1 | Exterior | (0' 0.0", 28' 0.0") | (0' 0.0", 0' 0.0") | 6.0" | 10' 0.0" | Footer, Stucco |
| 5 | Level 1 | Interior | (26' 0.0", 0' 0.0") | (26' 0.0", 28' 0.0") | 4.5" | 10' 0.0" | - |
| 6 | Level 1 | Interior | (26' 0.0", 16' 0.0") | (40' 0.0", 16' 0.0") | 4.5" | 10' 0.0" | - |

### Doors & Windows
| Kind | Subtype | Width | Height | Wall Span |
| :--- | :--- | ---: | ---: | :--- |
| Door | double (left, inswing) | 5' 0.0" | 7' 0.0" | (40' 0.0", 28' 0.0") -> (0' 0.0", 28' 0.0") |
| Door | single (left, inswing) | 2' 10.0" | 7' 0.0" | (26' 0.0", 0' 0.0") -> (26' 0.0", 28' 0.0") |
| Door | pocket (left, inswing) | 2' 8.0" | 7' 0.0" | (26' 0.0", 16' 0.0") -> (40' 0.0", 16' 0.0") |
| Window | casement | 3' 0.0" | 3' 0.0" | (0' 0.0", 0' 0.0") -> (40' 0.0", 0' 0.0") |
| Window | picture | 6' 0.0" | 5' 0.0" | (0' 0.0", 0' 0.0") -> (40' 0.0", 0' 0.0") |
| Window | picture | 8' 0.0" | 5' 0.0" | (0' 0.0", 28' 0.0") -> (0' 0.0", 0' 0.0") |
| Window | casement | 4' 0.0" | 4' 0.0" | (0' 0.0", 0' 0.0") -> (40' 0.0", 0' 0.0") |

## Manual QA Bug-Hunt Checklist
- [ ] Does toggling visibility or locking 'Level 1 — Furniture' hide/protect furniture cleanly?
- [ ] Do countertop drop-in cooktops and upper range hoods render above the base cabinet without snapping errors?
