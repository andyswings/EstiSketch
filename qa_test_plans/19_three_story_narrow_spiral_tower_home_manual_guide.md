# Plan 19: 3-Story Stacked Spiral-Stair Tower Home (24' x 24')

- **Difficulty Tier:** Complex
- **Reference Archive:** `19_three_story_narrow_spiral_tower_home.esk`
- **Target Living/Footprint Area:** ~1,728 sq ft
- **Stories / Levels:** 3
- **Roof System:** 6/12 Level 3 Hip Roof
- **Object Counts:** 16 walls | 5 rooms | 3 doors | 4 windows | 11 fixtures | 2 stairs | 1 roofs

## Features Exercised
- 3 building levels (0", 106", 212") with Dollhouse level slicing
- Stacked spiral staircases (L1->L2 and L2->L3) with auto circular cutouts
- Slab Level 1 + upper-story kitchen & suite

## Step-by-Step Manual Drawing Instructions

> **Coordinate & Unit Tip:** All dimensions below are in **feet and inches**. Start a **New Project** (`Ctrl+N`), verify **Snap** is enabled, and use the length-entry dialog (`L` while drawing a wall) or ruler readouts to hit exact spans.

### Phase 1: Level 1 (Slab) + Spiral Stair 1
1. Create a 24' 0" x 24' 0" Level 1 exterior shell, slab Entry Hall, and L1 Bath.
2. Place a Spiral Staircase (36" width, 6" center pole, 270 deg) at (16' 4", 16' 4") spanning Level 1 -> Level 2.

### Phase 2: Level 2 + Stacked Spiral Stair 2
1. Add Level 2 (elevation 8' 10") and trace the 24' 0" x 24' 0" perimeter.
2. Furnish L2 Kitchen & Living and place a second identical Spiral Staircase directly above at (16' 4", 16' 4") spanning Level 2 -> Level 3.

### Phase 3: Level 3 Suite & Hip Roof
1. Add Level 3 (elevation 17' 8"), draw the 24' 0" x 24' 0" shell, partition L3 Primary Bath & Primary Bedroom, and solve a 6/12 Hip roof.

## Exact Reference Geometry Schedule

### Rooms
| Room # | Name | Level | Type | Floor Pattern | Area (sq ft) |
| :--- | :--- | :--- | :--- | :--- | ---: |
| 101 | Entry & Utility Hall | Level 1 | living (Slab) | concrete | 476.0 |
| 102 | L1 Bath | Level 1 | bathroom | tile_grid | 100.0 |
| 201 | L2 Kitchen & Living | Level 2 | living | wood_plank | 576.0 |
| 301 | L3 Primary Bath | Level 3 | bathroom | tile_grid | 110.0 |
| 302 | L3 Primary Bedroom | Level 3 | bedroom | carpet | 466.0 |

### Walls
| # | Level | Kind | Start | End | Thick | Height | Notes |
| ---: | :--- | :--- | :--- | :--- | ---: | ---: | :--- |
| 1 | Level 1 | Exterior | (0' 0.0", 0' 0.0") | (24' 0.0", 0' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 2 | Level 1 | Exterior | (24' 0.0", 0' 0.0") | (24' 0.0", 24' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 3 | Level 1 | Exterior | (24' 0.0", 24' 0.0") | (0' 0.0", 24' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 4 | Level 1 | Exterior | (0' 0.0", 24' 0.0") | (0' 0.0", 0' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 5 | Level 1 | Interior | (10' 0.0", 0' 0.0") | (10' 0.0", 10' 0.0") | 4.5" | 8' 0.0" | - |
| 6 | Level 1 | Interior | (0' 0.0", 10' 0.0") | (10' 0.0", 10' 0.0") | 4.5" | 8' 0.0" | - |
| 7 | Level 2 | Exterior | (0' 0.0", 0' 0.0") | (24' 0.0", 0' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 8 | Level 2 | Exterior | (24' 0.0", 0' 0.0") | (24' 0.0", 24' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 9 | Level 2 | Exterior | (24' 0.0", 24' 0.0") | (0' 0.0", 24' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 10 | Level 2 | Exterior | (0' 0.0", 24' 0.0") | (0' 0.0", 0' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 11 | Level 3 | Exterior | (0' 0.0", 0' 0.0") | (24' 0.0", 0' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 12 | Level 3 | Exterior | (24' 0.0", 0' 0.0") | (24' 0.0", 24' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 13 | Level 3 | Exterior | (24' 0.0", 24' 0.0") | (0' 0.0", 24' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 14 | Level 3 | Exterior | (0' 0.0", 24' 0.0") | (0' 0.0", 0' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 15 | Level 3 | Interior | (10' 0.0", 0' 0.0") | (10' 0.0", 11' 0.0") | 4.5" | 8' 0.0" | - |
| 16 | Level 3 | Interior | (0' 0.0", 11' 0.0") | (10' 0.0", 11' 0.0") | 4.5" | 8' 0.0" | - |

### Doors & Windows
| Kind | Subtype | Width | Height | Wall Span |
| :--- | :--- | ---: | ---: | :--- |
| Door | single (left, inswing) | 3' 0.0" | 6' 8.0" | (24' 0.0", 24' 0.0") -> (0' 0.0", 24' 0.0") |
| Door | single (left, inswing) | 2' 6.0" | 6' 8.0" | (10' 0.0", 0' 0.0") -> (10' 0.0", 10' 0.0") |
| Door | single (left, inswing) | 2' 6.0" | 6' 8.0" | (10' 0.0", 0' 0.0") -> (10' 0.0", 11' 0.0") |
| Window | casement | 3' 0.0" | 3' 0.0" | (0' 0.0", 0' 0.0") -> (24' 0.0", 0' 0.0") |
| Window | picture | 6' 0.0" | 4' 0.0" | (0' 0.0", 0' 0.0") -> (24' 0.0", 0' 0.0") |
| Window | double_hung | 4' 0.0" | 4' 0.0" | (24' 0.0", 24' 0.0") -> (0' 0.0", 24' 0.0") |
| Window | casement | 3' 6.0" | 4' 0.0" | (0' 0.0", 0' 0.0") -> (24' 0.0", 0' 0.0") |

## Manual QA Bug-Hunt Checklist
- [ ] Do both Level 2 and Level 3 cut circular stair openings cleanly around the stacked spiral stairs?
- [ ] Does the 3D Dollhouse level slider cleanly slice through Level 1, Level 2, and Level 3?
