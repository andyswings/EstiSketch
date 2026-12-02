# Plan 17: 2-Story Urban Winder-Stair Townhouse (20' x 36')

- **Difficulty Tier:** Complex
- **Reference Archive:** `17_two_story_winder_stair_townhouse.esk`
- **Target Living/Footprint Area:** ~1,440 sq ft
- **Stories / Levels:** 2
- **Roof System:** 2/12 Metal Parapet-Style Gable Roof
- **Object Counts:** 14 walls | 6 rooms | 6 doors | 3 windows | 11 fixtures | 1 stairs | 1 roofs

## Features Exercised
- 8" thick brick party walls + 4.5" interior partitions
- L-shaped 3-winder staircase (winder_count=3) with pie treads & railings
- Tight urban 20' wide 2-story footprint

## Step-by-Step Manual Drawing Instructions

> **Coordinate & Unit Tip:** All dimensions below are in **feet and inches**. Start a **New Project** (`Ctrl+N`), verify **Snap** is enabled, and use the length-entry dialog (`L` while drawing a wall) or ruler readouts to hit exact spans.

### Phase 1: Level 1 & Winder Stair
1. Set exterior wall thickness to 8" (Brick) and draw a 20' 0" x 36' 0" shell.
2. Add the mid-level Powder Room, Kitchen, and place an L-Shaped Staircase with Winder Count = 3 at (12' 6", 10' 0") heading South.

### Phase 2: Level 2 & Low-Slope Roof
1. On Level 2, create North Suite, Shared Bath, Upper Stair Hall, and South Suite.
2. Solve a 2/12 Metal roof with 6" overhangs.

## Exact Reference Geometry Schedule

### Rooms
| Room # | Name | Level | Type | Floor Pattern | Area (sq ft) |
| :--- | :--- | :--- | :--- | :--- | ---: |
| 101 | Powder Room | Level 1 | bathroom | tile_hex | 54.0 |
| 102 | Townhouse Main Floor | Level 1 | living | wood_plank | 666.0 |
| 201 | North Suite | Level 2 | bedroom | carpet | 240.0 |
| 202 | Shared Bath | Level 2 | bathroom | tile_grid | 126.0 |
| 203 | Upper Stair Hall | Level 2 | hallway | wood_plank | 154.0 |
| 204 | South Suite | Level 2 | bedroom | carpet | 200.0 |

### Walls
| # | Level | Kind | Start | End | Thick | Height | Notes |
| ---: | :--- | :--- | :--- | :--- | ---: | ---: | :--- |
| 1 | Level 1 | Exterior | (0' 0.0", 0' 0.0") | (20' 0.0", 0' 0.0") | 8.0" | 8' 0.0" | Footer, Brick |
| 2 | Level 1 | Exterior | (20' 0.0", 0' 0.0") | (20' 0.0", 36' 0.0") | 8.0" | 8' 0.0" | Footer, Brick |
| 3 | Level 1 | Exterior | (20' 0.0", 36' 0.0") | (0' 0.0", 36' 0.0") | 8.0" | 8' 0.0" | Footer, Brick |
| 4 | Level 1 | Exterior | (0' 0.0", 36' 0.0") | (0' 0.0", 0' 0.0") | 8.0" | 8' 0.0" | Footer, Brick |
| 5 | Level 1 | Interior | (0' 0.0", 12' 0.0") | (9' 0.0", 12' 0.0") | 4.5" | 8' 0.0" | - |
| 6 | Level 1 | Interior | (9' 0.0", 12' 0.0") | (9' 0.0", 18' 0.0") | 4.5" | 8' 0.0" | - |
| 7 | Level 1 | Interior | (0' 0.0", 18' 0.0") | (9' 0.0", 18' 0.0") | 4.5" | 8' 0.0" | - |
| 8 | Level 2 | Exterior | (0' 0.0", 0' 0.0") | (20' 0.0", 0' 0.0") | 8.0" | 8' 0.0" | Footer, Brick |
| 9 | Level 2 | Exterior | (20' 0.0", 0' 0.0") | (20' 0.0", 36' 0.0") | 8.0" | 8' 0.0" | Footer, Brick |
| 10 | Level 2 | Exterior | (20' 0.0", 36' 0.0") | (0' 0.0", 36' 0.0") | 8.0" | 8' 0.0" | Footer, Brick |
| 11 | Level 2 | Exterior | (0' 0.0", 36' 0.0") | (0' 0.0", 0' 0.0") | 8.0" | 8' 0.0" | Footer, Brick |
| 12 | Level 2 | Interior | (0' 0.0", 12' 0.0") | (20' 0.0", 12' 0.0") | 4.5" | 8' 0.0" | - |
| 13 | Level 2 | Interior | (0' 0.0", 26' 0.0") | (20' 0.0", 26' 0.0") | 4.5" | 8' 0.0" | - |
| 14 | Level 2 | Interior | (9' 0.0", 12' 0.0") | (9' 0.0", 26' 0.0") | 4.5" | 8' 0.0" | - |

### Doors & Windows
| Kind | Subtype | Width | Height | Wall Span |
| :--- | :--- | ---: | ---: | :--- |
| Door | single (left, inswing) | 3' 0.0" | 6' 8.0" | (20' 0.0", 36' 0.0") -> (0' 0.0", 36' 0.0") |
| Door | sliding (left, inswing) | 5' 0.0" | 6' 8.0" | (0' 0.0", 0' 0.0") -> (20' 0.0", 0' 0.0") |
| Door | single (left, inswing) | 2' 4.0" | 6' 8.0" | (9' 0.0", 12' 0.0") -> (9' 0.0", 18' 0.0") |
| Door | single (left, outswing) | 2' 8.0" | 6' 8.0" | (0' 0.0", 12' 0.0") -> (20' 0.0", 12' 0.0") |
| Door | single (left, inswing) | 2' 6.0" | 6' 8.0" | (9' 0.0", 12' 0.0") -> (9' 0.0", 26' 0.0") |
| Door | single (right, inswing) | 2' 8.0" | 6' 8.0" | (0' 0.0", 26' 0.0") -> (20' 0.0", 26' 0.0") |
| Window | casement | 3' 0.0" | 3' 0.0" | (0' 0.0", 0' 0.0") -> (20' 0.0", 0' 0.0") |
| Window | double_hung | 4' 0.0" | 4' 0.0" | (0' 0.0", 0' 0.0") -> (20' 0.0", 0' 0.0") |
| Window | double_hung | 4' 0.0" | 4' 0.0" | (20' 0.0", 36' 0.0") -> (0' 0.0", 36' 0.0") |

## Manual QA Bug-Hunt Checklist
- [ ] Do the 3 pie-shaped winder treads render cleanly in 2D and 3D with continuous handrails?
- [ ] Does the 8" exterior wall thickness stay consistent when bisecting with 4.5" walls?
