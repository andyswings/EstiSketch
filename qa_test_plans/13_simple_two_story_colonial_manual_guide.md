# Plan 13: 2-Story Colonial with Straight Staircase (32' x 24')

- **Difficulty Tier:** Intermediate-Complex
- **Reference Archive:** `13_simple_two_story_colonial.esk`
- **Target Living/Footprint Area:** ~1,536 sq ft
- **Stories / Levels:** 2
- **Roof System:** 6/12 Level 2 Gable Roof (18" overhangs)
- **Object Counts:** 14 walls | 8 rooms | 7 doors | 5 windows | 12 fixtures | 1 stairs | 1 roofs

## Features Exercised
- 2-story level elevation (0" & 106") + Level Ghosting reference alignment
- Straight staircase hugging North exterior wall spanning Level 1 -> Level 2
- 3-bedroom 1.5-bath upper-level room layout + Level 2 roof

## Step-by-Step Manual Drawing Instructions

> **Coordinate & Unit Tip:** All dimensions below are in **feet and inches**. Start a **New Project** (`Ctrl+N`), verify **Snap** is enabled, and use the length-entry dialog (`L` while drawing a wall) or ruler readouts to hit exact spans.

### Phase 1: Level 1 Shell & Straight Stair
1. On Level 1, draw a 32' 0" x 24' 0" exterior loop (6" walls, 8' 0" tall).
2. Divide Kitchen/Dining (NW, 13' 0" x 16' 0") and fully walled Powder Room (SW, 13' 0" x 8' 0"), then place Kitchen, Powder Room, and Living furniture.
3. Use Add Stair (Straight, 36" wide, 14 steps, Total Rise 8' 10") flush against the North wall at (17' 0", 1' 9") pointing East (+X).

### Phase 2: Level 2 Shell, Stair Cutout & Rooms
1. Add Level 2 (elevation 8' 10", height 8' 0"). Enable Ghost Level 1 to trace the exact 32' 0" x 24' 0" perimeter directly above Level 1.
2. Partition Level 2 into Upper Hall (covering the stair landing), 3 Bedrooms, and Full Bath with unobstructed door clearance.
3. Verify the automatic stair hole appears in Upper Hall on Level 2 and passes into 3D cleanly.

### Phase 3: Level 2 Roof
1. On Level 2, mark North & South walls as Eave, West & East as Gable, and generate a 6/12 roof.

## Exact Reference Geometry Schedule

### Rooms
| Room # | Name | Level | Type | Floor Pattern | Area (sq ft) |
| :--- | :--- | :--- | :--- | :--- | ---: |
| 101 | Kitchen / Dining | Level 1 | kitchen | tile_grid | 208.0 |
| 102 | Powder Room | Level 1 | bathroom | tile_hex | 104.0 |
| 103 | Living & Stair Hall | Level 1 | living | wood_plank | 456.0 |
| 201 | Upper Hall | Level 2 | hallway | wood_plank | 210.0 |
| 202 | Bedroom 1 | Level 2 | bedroom | carpet | 110.0 |
| 203 | Bedroom 2 | Level 2 | bedroom | carpet | 210.0 |
| 204 | Full Bath | Level 2 | bathroom | tile_grid | 98.0 |
| 205 | Bedroom 3 | Level 2 | bedroom | carpet | 140.0 |

### Walls
| # | Level | Kind | Start | End | Thick | Height | Notes |
| ---: | :--- | :--- | :--- | :--- | ---: | ---: | :--- |
| 1 | Level 1 | Exterior | (0' 0.0", 0' 0.0") | (32' 0.0", 0' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 2 | Level 1 | Exterior | (32' 0.0", 0' 0.0") | (32' 0.0", 24' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 3 | Level 1 | Exterior | (32' 0.0", 24' 0.0") | (0' 0.0", 24' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 4 | Level 1 | Exterior | (0' 0.0", 24' 0.0") | (0' 0.0", 0' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 5 | Level 1 | Interior | (13' 0.0", 0' 0.0") | (13' 0.0", 24' 0.0") | 4.5" | 8' 0.0" | - |
| 6 | Level 1 | Interior | (0' 0.0", 16' 0.0") | (13' 0.0", 16' 0.0") | 4.5" | 8' 0.0" | - |
| 7 | Level 2 | Exterior | (0' 0.0", 0' 0.0") | (32' 0.0", 0' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 8 | Level 2 | Exterior | (32' 0.0", 0' 0.0") | (32' 0.0", 24' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 9 | Level 2 | Exterior | (32' 0.0", 24' 0.0") | (0' 0.0", 24' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 10 | Level 2 | Exterior | (0' 0.0", 24' 0.0") | (0' 0.0", 0' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 11 | Level 2 | Interior | (0' 0.0", 10' 0.0") | (32' 0.0", 10' 0.0") | 4.5" | 8' 0.0" | - |
| 12 | Level 2 | Interior | (11' 0.0", 0' 0.0") | (11' 0.0", 10' 0.0") | 4.5" | 8' 0.0" | - |
| 13 | Level 2 | Interior | (15' 0.0", 10' 0.0") | (15' 0.0", 24' 0.0") | 4.5" | 8' 0.0" | - |
| 14 | Level 2 | Interior | (22' 0.0", 10' 0.0") | (22' 0.0", 24' 0.0") | 4.5" | 8' 0.0" | - |

### Doors & Windows
| Kind | Subtype | Width | Height | Wall Span |
| :--- | :--- | ---: | ---: | :--- |
| Door | single (left, inswing) | 3' 0.0" | 6' 8.0" | (32' 0.0", 24' 0.0") -> (0' 0.0", 24' 0.0") |
| Door | frame (left, inswing) | 4' 0.0" | 6' 8.0" | (13' 0.0", 0' 0.0") -> (13' 0.0", 24' 0.0") |
| Door | single (right, inswing) | 2' 6.0" | 6' 8.0" | (13' 0.0", 0' 0.0") -> (13' 0.0", 24' 0.0") |
| Door | single (left, inswing) | 2' 8.0" | 6' 8.0" | (11' 0.0", 0' 0.0") -> (11' 0.0", 10' 0.0") |
| Door | single (left, inswing) | 2' 8.0" | 6' 8.0" | (0' 0.0", 10' 0.0") -> (32' 0.0", 10' 0.0") |
| Door | single (left, inswing) | 2' 6.0" | 6' 8.0" | (0' 0.0", 10' 0.0") -> (32' 0.0", 10' 0.0") |
| Door | single (right, inswing) | 2' 8.0" | 6' 8.0" | (0' 0.0", 10' 0.0") -> (32' 0.0", 10' 0.0") |
| Window | casement | 3' 0.0" | 3' 0.0" | (0' 0.0", 0' 0.0") -> (32' 0.0", 0' 0.0") |
| Window | double_hung | 4' 0.0" | 4' 0.0" | (32' 0.0", 0' 0.0") -> (32' 0.0", 24' 0.0") |
| Window | double_hung | 3' 6.0" | 4' 0.0" | (0' 0.0", 0' 0.0") -> (32' 0.0", 0' 0.0") |
| Window | double_hung | 3' 6.0" | 4' 0.0" | (32' 0.0", 24' 0.0") -> (0' 0.0", 24' 0.0") |
| Window | double_hung | 3' 6.0" | 4' 0.0" | (32' 0.0", 24' 0.0") -> (0' 0.0", 24' 0.0") |

## Manual QA Bug-Hunt Checklist
- [ ] Does the Level 2 Upper Hall automatically cut a clean floor opening above the Level 1 straight stair?
- [ ] When Level 1 is isolated in 3D view, are Level 2 roofs and gable infills cleanly hidden?
- [ ] Is the Powder Room completely enclosed by walls on all 4 sides and clear of stairs/doors?
