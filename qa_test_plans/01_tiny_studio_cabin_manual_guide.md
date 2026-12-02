# Plan 01: Tiny Studio Cabin (24' x 16')

- **Difficulty Tier:** Simple
- **Reference Archive:** `01_tiny_studio_cabin.esk`
- **Target Living/Footprint Area:** ~384 sq ft
- **Stories / Levels:** 1
- **Roof System:** 6/12 Gable Roof (18" overhangs)
- **Object Counts:** 4 walls | 1 rooms | 1 doors | 4 windows | 8 fixtures | 0 stairs | 1 roofs

## Features Exercised
- Closed 4-wall rectangle loop & 90-degree wall snapping
- Auto-enclosed Room creation, room tag & wood plank pattern
- Single entry door + sliding, double-hung & casement windows
- Wall-snapped + object-to-object snapped kitchenette & furniture
- Basic gable roof & exterior dimension chains

## Step-by-Step Manual Drawing Instructions

> **Coordinate & Unit Tip:** All dimensions below are in **feet and inches**. Start a **New Project** (`Ctrl+N`), verify **Snap** is enabled, and use the length-entry dialog (`L` while drawing a wall) or ruler readouts to hit exact spans.

### Phase 1: Exterior Shell
1. Select Draw Walls and click origin (0' 0", 0' 0"). Set wall thickness to 6" and height to 8' 0".
2. Draw East 24' 0", South 16' 0", West 24' 0", and snap North back to the start point to close the 4-wall loop; double-click to finish.

### Phase 2: Room & Openings
1. Select Draw Rooms and double-click inside the perimeter to auto-create the Studio room; name it 'Studio', number '101', pattern 'wood_plank'.
2. Use Add Doors to place a 36" x 80" single inswing door centered on the South wall (12' 0" from West corner).
3. Use Add Windows to add a 48" sliding window centered on the North wall and 36" windows centered on the West and East walls.

### Phase 3: Kitchenette & Furniture
1. Place a Refrigerator at the NW corner along the North wall, then snap a 36" Sink Base Cabinet, 30" Range/Stove, and 24" Base Cabinet side-by-side to its right.
2. Place a Range Hood above the range/stove and a 24" Upper Cabinet above the base cabinet (keeping the sink window unobstructed).
3. Place a Queen Bed in the NE corner and a Sofa along the SW wall facing inward.

### Phase 4: Roof, Dimensions & 3D Check
1. Switch to Design Roof, mark North & South walls as Eave and West & East walls as Gable, then generate a 6/12 roof with 1' 6" overhang.
2. Add Dimension Chains along the North (24' 0") and West (16' 0") exterior walls.
3. Open 3D View to verify walls, door/window cutouts, roof gables, and cabinet heights.

## Exact Reference Geometry Schedule

### Rooms
| Room # | Name | Level | Type | Floor Pattern | Area (sq ft) |
| :--- | :--- | :--- | :--- | :--- | ---: |
| 101 | Studio | Level 1 | living | wood_plank | 384.0 |

### Walls
| # | Level | Kind | Start | End | Thick | Height | Notes |
| ---: | :--- | :--- | :--- | :--- | ---: | ---: | :--- |
| 1 | Level 1 | Exterior | (0' 0.0", 0' 0.0") | (24' 0.0", 0' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 2 | Level 1 | Exterior | (24' 0.0", 0' 0.0") | (24' 0.0", 16' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 3 | Level 1 | Exterior | (24' 0.0", 16' 0.0") | (0' 0.0", 16' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 4 | Level 1 | Exterior | (0' 0.0", 16' 0.0") | (0' 0.0", 0' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |

### Doors & Windows
| Kind | Subtype | Width | Height | Wall Span |
| :--- | :--- | ---: | ---: | :--- |
| Door | single (left, inswing) | 3' 0.0" | 6' 8.0" | (24' 0.0", 16' 0.0") -> (0' 0.0", 16' 0.0") |
| Window | casement | 3' 0.0" | 3' 0.0" | (0' 0.0", 0' 0.0") -> (24' 0.0", 0' 0.0") |
| Window | sliding | 4' 0.0" | 3' 6.0" | (0' 0.0", 0' 0.0") -> (24' 0.0", 0' 0.0") |
| Window | double_hung | 3' 0.0" | 4' 0.0" | (0' 0.0", 16' 0.0") -> (0' 0.0", 0' 0.0") |
| Window | casement | 3' 0.0" | 4' 0.0" | (24' 0.0", 0' 0.0") -> (24' 0.0", 16' 0.0") |

## Manual QA Bug-Hunt Checklist
- [ ] Does closing the 4-wall loop snap cleanly to the start endpoint without leaving a tiny gap?
- [ ] Do the base cabinets snap to both the North wall and each other without overlapping?
- [ ] Does double-clicking inside the closed wall loop create the Studio room cleanly?
