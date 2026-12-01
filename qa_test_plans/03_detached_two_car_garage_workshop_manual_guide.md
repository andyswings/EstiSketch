# Plan 03: Detached 2-Car Garage & Workshop (30' x 24')

- **Difficulty Tier:** Simple
- **Reference Archive:** `03_detached_two_car_garage_workshop.esk`
- **Target Living/Footprint Area:** ~720 sq ft
- **Stories / Levels:** 1
- **Roof System:** 5/12 Gable Roof (12" overhangs)
- **Object Counts:** 4 walls | 1 rooms | 2 doors | 2 windows | 12 fixtures | 0 stairs | 1 roofs

## Features Exercised
- Foundation slab room (is_slab=True, 6" thickness) & wall footers
- 16' wide overhead Garage Door + 36" man door
- Cabinet Run tool (Draw Cabinet Run) + mechanical/utility fixtures
- Exterior A/C condenser placement & Slab fixture elevation resolution

## Step-by-Step Manual Drawing Instructions

> **Coordinate & Unit Tip:** All dimensions below are in **feet and inches**. Start a **New Project** (`Ctrl+N`), verify **Snap** is enabled, and use the length-entry dialog (`L` while drawing a wall) or ruler readouts to hit exact spans.

### Phase 1: Garage Shell & Slab
1. Draw a 30' 0" x 24' 0" closed exterior loop (6" thick, 9' 0" tall) and enable Footers on all 4 walls in Properties.
2. Create the room inside, set Room Type to 'garage', Floor Pattern to 'concrete', and enable Slab with 6" thickness.

### Phase 2: Garage & Man Doors
1. Place a 16' 0" (192") Garage Door on the South wall centered 12' 0" from the SW corner.
2. Place a 36" single man door near the SE corner on the East wall and 60" sliding windows on the North and West walls.

### Phase 3: Workbench Run & Mechanicals
1. Use Draw Cabinet Run along the North wall from x=2' 0" to x=12' 0" to generate workbench base & upper cabinets.
2. Place a Utility Sink, Water Heater, and Furnace along the NE wall, plus an A/C Condenser outside the East wall.

### Phase 4: Roof & Annotations
1. Generate a 5/12 Gable roof with 12" overhangs and add a dimension chain and leader callout.

## Exact Reference Geometry Schedule

### Rooms
| Room # | Name | Level | Type | Floor Pattern | Area (sq ft) |
| :--- | :--- | :--- | :--- | :--- | ---: |
| 101 | 2-Car Garage & Workshop | Level 1 | garage (Slab) | concrete | 720.0 |

### Walls
| # | Level | Kind | Start | End | Thick | Height | Notes |
| ---: | :--- | :--- | :--- | :--- | ---: | ---: | :--- |
| 1 | Level 1 | Exterior | (0' 0.0", 0' 0.0") | (30' 0.0", 0' 0.0") | 6.0" | 9' 0.0" | Footer, Stucco |
| 2 | Level 1 | Exterior | (30' 0.0", 0' 0.0") | (30' 0.0", 24' 0.0") | 6.0" | 9' 0.0" | Footer, Stucco |
| 3 | Level 1 | Exterior | (30' 0.0", 24' 0.0") | (0' 0.0", 24' 0.0") | 6.0" | 9' 0.0" | Footer, Stucco |
| 4 | Level 1 | Exterior | (0' 0.0", 24' 0.0") | (0' 0.0", 0' 0.0") | 6.0" | 9' 0.0" | Footer, Stucco |

### Doors & Windows
| Kind | Subtype | Width | Height | Wall Span |
| :--- | :--- | ---: | ---: | :--- |
| Door | garage (left, inswing) | 16' 0.0" | 7' 0.0" | (30' 0.0", 24' 0.0") -> (0' 0.0", 24' 0.0") |
| Door | single (right, inswing) | 3' 0.0" | 6' 8.0" | (30' 0.0", 0' 0.0") -> (30' 0.0", 24' 0.0") |
| Window | sliding | 5' 0.0" | 3' 0.0" | (0' 0.0", 0' 0.0") -> (30' 0.0", 0' 0.0") |
| Window | sliding | 5' 0.0" | 3' 0.0" | (0' 0.0", 24' 0.0") -> (0' 0.0", 0' 0.0") |

## Manual QA Bug-Hunt Checklist
- [ ] Do all workbench and mechanical fixtures auto-resolve to +6.0" slab base elevation?
- [ ] Does the 16' garage door render cleanly with dashed overhead tracks in 2D and cutout in 3D?
- [ ] Does Draw Cabinet Run pack modular cabinets smoothly along the 10' span?
