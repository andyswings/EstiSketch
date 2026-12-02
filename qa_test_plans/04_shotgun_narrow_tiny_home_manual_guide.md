# Plan 04: Narrow Shotgun Tiny Home (40' x 12')

- **Difficulty Tier:** Simple
- **Reference Archive:** `04_shotgun_narrow_tiny_home.esk`
- **Target Living/Footprint Area:** ~480 sq ft
- **Stories / Levels:** 1
- **Roof System:** 3/12 Low-Slope Gable Roof
- **Object Counts:** 6 walls | 3 rooms | 3 doors | 5 windows | 10 fixtures | 0 stairs | 1 roofs

## Features Exercised
- Long narrow shotgun proportions with 2 bisecting interior partitions
- Sliding patio door + opposing galley kitchen runs
- Low-slope 3/12 roof & narrow clearance checks

## Step-by-Step Manual Drawing Instructions

> **Coordinate & Unit Tip:** All dimensions below are in **feet and inches**. Start a **New Project** (`Ctrl+N`), verify **Snap** is enabled, and use the length-entry dialog (`L` while drawing a wall) or ruler readouts to hit exact spans.

### Phase 1: Perimeter & Bisecting Walls
1. Draw a 40' 0" x 12' 0" closed exterior loop (6" thick).
2. Draw two 4.5" interior bisecting walls across the 12' 0" width at x = 22' 0" and x = 31' 0".

### Phase 2: Rooms, Sliding Door & Windows
1. Create Living & Galley Kitchen, Bedroom, and Bathroom rooms.
2. Place a 60" Sliding door centered on the West wall and 32"/30" interior doors along the bottom corridor.

### Phase 3: Galley Kitchen, Bath & Low-Slope Roof
1. Place opposing kitchen appliances/cabinets along North and South walls near x = 15' 0"–19' 0".
2. Furnish Bedroom (twin bed) and Bath (tub, toilet, vanity) and generate a 3/12 Gable roof.

## Exact Reference Geometry Schedule

### Rooms
| Room # | Name | Level | Type | Floor Pattern | Area (sq ft) |
| :--- | :--- | :--- | :--- | :--- | ---: |
| 101 | Living & Galley Kitchen | Level 1 | living | wood_plank | 264.0 |
| 102 | Bedroom | Level 1 | bedroom | wood_plank | 108.0 |
| 103 | Bathroom | Level 1 | bathroom | tile_hex | 108.0 |

### Walls
| # | Level | Kind | Start | End | Thick | Height | Notes |
| ---: | :--- | :--- | :--- | :--- | ---: | ---: | :--- |
| 1 | Level 1 | Exterior | (0' 0.0", 0' 0.0") | (40' 0.0", 0' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 2 | Level 1 | Exterior | (40' 0.0", 0' 0.0") | (40' 0.0", 12' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 3 | Level 1 | Exterior | (40' 0.0", 12' 0.0") | (0' 0.0", 12' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 4 | Level 1 | Exterior | (0' 0.0", 12' 0.0") | (0' 0.0", 0' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 5 | Level 1 | Interior | (22' 0.0", 0' 0.0") | (22' 0.0", 12' 0.0") | 4.5" | 8' 0.0" | - |
| 6 | Level 1 | Interior | (31' 0.0", 0' 0.0") | (31' 0.0", 12' 0.0") | 4.5" | 8' 0.0" | - |

### Doors & Windows
| Kind | Subtype | Width | Height | Wall Span |
| :--- | :--- | ---: | ---: | :--- |
| Door | sliding (left, inswing) | 5' 0.0" | 6' 8.0" | (0' 0.0", 12' 0.0") -> (0' 0.0", 0' 0.0") |
| Door | single (left, inswing) | 2' 8.0" | 6' 8.0" | (22' 0.0", 0' 0.0") -> (22' 0.0", 12' 0.0") |
| Door | single (left, inswing) | 2' 6.0" | 6' 8.0" | (31' 0.0", 0' 0.0") -> (31' 0.0", 12' 0.0") |
| Window | picture | 4' 0.0" | 3' 6.0" | (0' 0.0", 0' 0.0") -> (40' 0.0", 0' 0.0") |
| Window | casement | 3' 0.0" | 3' 0.0" | (0' 0.0", 0' 0.0") -> (40' 0.0", 0' 0.0") |
| Window | picture | 4' 0.0" | 4' 0.0" | (40' 0.0", 12' 0.0") -> (0' 0.0", 12' 0.0") |
| Window | casement | 3' 0.0" | 3' 6.0" | (0' 0.0", 0' 0.0") -> (40' 0.0", 0' 0.0") |
| Window | awning | 2' 6.0" | 2' 0.0" | (40' 0.0", 0' 0.0") -> (40' 0.0", 12' 0.0") |

## Manual QA Bug-Hunt Checklist
- [ ] Do opposing galley cabinets maintain comfortable aisle width without triggering walkway warnings?
- [ ] Does rotating the vanity 90 degrees onto the East bath wall stay flush against the wall?
