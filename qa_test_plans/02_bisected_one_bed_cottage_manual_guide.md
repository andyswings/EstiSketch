# Plan 02: Bisected One-Bedroom Cottage (30' x 20')

- **Difficulty Tier:** Simple
- **Reference Archive:** `02_bisected_one_bed_cottage.esk`
- **Target Living/Footprint Area:** ~600 sq ft
- **Stories / Levels:** 1
- **Roof System:** 6/12 Gable Roof (18" overhangs)
- **Object Counts:** 6 walls | 3 rooms | 3 doors | 4 windows | 11 fixtures | 0 stairs | 1 roofs

## Features Exercised
- Bisecting closed room with 90-degree vertical & horizontal interior walls
- Mixed wall thicknesses (6" exterior, 4.5" interior)
- Pocket door vs single swing doors + room auto-detection on sub-rooms
- Object-to-object cabinet snapping & bathroom fixture clearances

## Step-by-Step Manual Drawing Instructions

> **Coordinate & Unit Tip:** All dimensions below are in **feet and inches**. Start a **New Project** (`Ctrl+N`), verify **Snap** is enabled, and use the length-entry dialog (`L` while drawing a wall) or ruler readouts to hit exact spans.

### Phase 1: Exterior Perimeter
1. Draw a 30' 0" x 20' 0" closed exterior loop (6" thick, 8' 0" tall).

### Phase 2: Bisecting Interior Walls
1. Switch wall thickness to 4.5". Start on the North wall at 18' 0" from the NW corner and draw straight South 20' 0" to bisect the room.
2. Verify the bisecting wall stays locked at 90 degrees even as the cursor approaches the South wall.
3. Draw a horizontal 4.5" partition from the bisecting wall (at 11' 0" down) 12' 0" East to the East exterior wall.

### Phase 3: Rooms, Doors & Windows
1. Double-click inside each of the three enclosed spaces to create Living/Kitchen, Bedroom, and Bath rooms with wood_plank, carpet, and tile_grid patterns.
2. Add a 36" exterior entry door on the SW wall, a 32" Bedroom swing door at the upper divider, and a 30" Pocket Door into the Bath.
3. Add double-hung, casement, sliding, and awning windows per the schedule.

### Phase 4: Kitchen, Bath & Roof
1. Place the North wall kitchen appliances and cabinets, snapping adjacent units edge-to-edge.
2. Place the Bath tub (SE corner), toilet (South wall), and 36" vanity (North bath divider wall).
3. Mark North & South exterior walls as Eave, East & West as Gable, and generate a 6/12 roof.

## Exact Reference Geometry Schedule

### Rooms
| Room # | Name | Level | Type | Floor Pattern | Area (sq ft) |
| :--- | :--- | :--- | :--- | :--- | ---: |
| 101 | Living / Kitchen | Level 1 | living | wood_plank | 360.0 |
| 102 | Bedroom | Level 1 | bedroom | carpet | 132.0 |
| 103 | Bath | Level 1 | bathroom | tile_grid | 108.0 |

### Walls
| # | Level | Kind | Start | End | Thick | Height | Notes |
| ---: | :--- | :--- | :--- | :--- | ---: | ---: | :--- |
| 1 | Level 1 | Exterior | (0' 0.0", 0' 0.0") | (30' 0.0", 0' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 2 | Level 1 | Exterior | (30' 0.0", 0' 0.0") | (30' 0.0", 20' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 3 | Level 1 | Exterior | (30' 0.0", 20' 0.0") | (0' 0.0", 20' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 4 | Level 1 | Exterior | (0' 0.0", 20' 0.0") | (0' 0.0", 0' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 5 | Level 1 | Interior | (18' 0.0", 0' 0.0") | (18' 0.0", 20' 0.0") | 4.5" | 8' 0.0" | - |
| 6 | Level 1 | Interior | (18' 0.0", 11' 0.0") | (30' 0.0", 11' 0.0") | 4.5" | 8' 0.0" | - |

### Doors & Windows
| Kind | Subtype | Width | Height | Wall Span |
| :--- | :--- | ---: | ---: | :--- |
| Door | single (left, inswing) | 3' 0.0" | 6' 8.0" | (30' 0.0", 20' 0.0") -> (0' 0.0", 20' 0.0") |
| Door | single (right, inswing) | 2' 8.0" | 6' 8.0" | (18' 0.0", 0' 0.0") -> (18' 0.0", 20' 0.0") |
| Door | pocket (left, inswing) | 2' 6.0" | 6' 8.0" | (18' 0.0", 0' 0.0") -> (18' 0.0", 20' 0.0") |
| Window | double_hung | 4' 0.0" | 4' 0.0" | (0' 0.0", 0' 0.0") -> (30' 0.0", 0' 0.0") |
| Window | casement | 3' 6.0" | 4' 0.0" | (0' 0.0", 0' 0.0") -> (30' 0.0", 0' 0.0") |
| Window | sliding | 4' 0.0" | 3' 6.0" | (0' 0.0", 20' 0.0") -> (0' 0.0", 0' 0.0") |
| Window | awning | 2' 6.0" | 2' 0.0" | (30' 0.0", 0' 0.0") -> (30' 0.0", 20' 0.0") |

## Manual QA Bug-Hunt Checklist
- [ ] Does the vertical bisecting wall stay strictly vertical when snapping onto the South wall?
- [ ] Does double-clicking inside each bisected zone generate three separate rooms without overlap?
- [ ] Does the pocket door render and pass clearance checks in the 9' 0" bath divider span?
