# Plan 07: L-Shaped Courtyard Ranch + Office (48' x 44')

- **Difficulty Tier:** Moderate
- **Reference Archive:** `07_l_shaped_courtyard_ranch.esk`
- **Target Living/Footprint Area:** ~1,536 sq ft
- **Stories / Levels:** 1
- **Roof System:** 6/12 Intersecting L-Gable Roof (2 ridges + valley)
- **Object Counts:** 10 walls | 5 rooms | 5 doors | 6 windows | 13 fixtures | 0 stairs | 1 roofs

## Features Exercised
- 6-vertex concave L-shaped exterior loop
- Intersecting gable roof solver (ridges + valley + hip junction)
- Office furniture suite + courtyard sliding glass door + 45 deg North azimuth

## Step-by-Step Manual Drawing Instructions

> **Coordinate & Unit Tip:** All dimensions below are in **feet and inches**. Start a **New Project** (`Ctrl+N`), verify **Snap** is enabled, and use the length-entry dialog (`L` while drawing a wall) or ruler readouts to hit exact spans.

### Phase 1: 6-Vertex L-Perimeter
1. Draw the clockwise L-shaped 6" exterior loop: (0,0) -> (48',0) -> (48',44') -> (24',44') -> (24',20') -> (0,20') -> close.

### Phase 2: Interior Walls & Rooms
1. Add 4.5" interior dividers at x=8' (Office), x=24' (Living/Bedroom 1), y=30' (Bed 2/Bath), and x=38' (Bath).
2. Create Office, Living/Kitchen, Bedroom 1, Bedroom 2, and Bath rooms.

### Phase 3: Openings, Furniture, Compass & L-Roof
1. Place a 72" sliding door onto the courtyard wall, office desk/chair/bookshelf, kitchen run, beds, and bath fixtures.
2. Drag the North Compass to 45 degrees. Mark West and South-wing bottom walls as Gable, the other 4 exterior walls as Eave, and generate a 6/12 roof.

## Exact Reference Geometry Schedule

### Rooms
| Room # | Name | Level | Type | Floor Pattern | Area (sq ft) |
| :--- | :--- | :--- | :--- | :--- | ---: |
| 101 | Office | Level 1 | office | wood_plank | 160.0 |
| 102 | Living / Kitchen | Level 1 | living | wood_plank | 320.0 |
| 103 | Bedroom 1 | Level 1 | bedroom | carpet | 720.0 |
| 104 | Bedroom 2 | Level 1 | bedroom | carpet | 196.0 |
| 105 | Bath | Level 1 | bathroom | tile_grid | 140.0 |

### Walls
| # | Level | Kind | Start | End | Thick | Height | Notes |
| ---: | :--- | :--- | :--- | :--- | ---: | ---: | :--- |
| 1 | Level 1 | Exterior | (0' 0.0", 0' 0.0") | (48' 0.0", 0' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 2 | Level 1 | Exterior | (48' 0.0", 0' 0.0") | (48' 0.0", 44' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 3 | Level 1 | Exterior | (48' 0.0", 44' 0.0") | (24' 0.0", 44' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 4 | Level 1 | Exterior | (24' 0.0", 44' 0.0") | (24' 0.0", 20' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 5 | Level 1 | Exterior | (24' 0.0", 20' 0.0") | (0' 0.0", 20' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 6 | Level 1 | Exterior | (0' 0.0", 20' 0.0") | (0' 0.0", 0' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 7 | Level 1 | Interior | (8' 0.0", 0' 0.0") | (8' 0.0", 20' 0.0") | 4.5" | 8' 0.0" | - |
| 8 | Level 1 | Interior | (24' 0.0", 0' 0.0") | (24' 0.0", 20' 0.0") | 4.5" | 8' 0.0" | - |
| 9 | Level 1 | Interior | (24' 0.0", 30' 0.0") | (48' 0.0", 30' 0.0") | 4.5" | 8' 0.0" | - |
| 10 | Level 1 | Interior | (38' 0.0", 30' 0.0") | (38' 0.0", 44' 0.0") | 4.5" | 8' 0.0" | - |

### Doors & Windows
| Kind | Subtype | Width | Height | Wall Span |
| :--- | :--- | ---: | ---: | :--- |
| Door | sliding (left, inswing) | 6' 0.0" | 6' 8.0" | (24' 0.0", 20' 0.0") -> (0' 0.0", 20' 0.0") |
| Door | single (left, inswing) | 2' 8.0" | 6' 8.0" | (8' 0.0", 0' 0.0") -> (8' 0.0", 20' 0.0") |
| Door | single (left, inswing) | 2' 8.0" | 6' 8.0" | (24' 0.0", 0' 0.0") -> (24' 0.0", 20' 0.0") |
| Door | single (left, inswing) | 2' 8.0" | 6' 8.0" | (24' 0.0", 30' 0.0") -> (48' 0.0", 30' 0.0") |
| Door | single (left, inswing) | 2' 6.0" | 6' 8.0" | (38' 0.0", 30' 0.0") -> (38' 0.0", 44' 0.0") |
| Window | casement | 3' 0.0" | 3' 0.0" | (0' 0.0", 0' 0.0") -> (48' 0.0", 0' 0.0") |
| Window | double_hung | 4' 0.0" | 4' 0.0" | (0' 0.0", 0' 0.0") -> (48' 0.0", 0' 0.0") |
| Window | casement | 3' 0.0" | 4' 0.0" | (0' 0.0", 20' 0.0") -> (0' 0.0", 0' 0.0") |
| Window | double_hung | 4' 0.0" | 4' 0.0" | (48' 0.0", 44' 0.0") -> (24' 0.0", 44' 0.0") |
| Window | double_hung | 4' 0.0" | 4' 0.0" | (48' 0.0", 0' 0.0") -> (48' 0.0", 44' 0.0") |
| Window | awning | 2' 6.0" | 2' 0.0" | (48' 0.0", 0' 0.0") -> (48' 0.0", 44' 0.0") |

## Manual QA Bug-Hunt Checklist
- [ ] Does the L-shaped roof solver generate two intersecting ridges and a clean valley?
- [ ] Does rotating the North Compass persist cleanly in .esk and 3D sun direction?
