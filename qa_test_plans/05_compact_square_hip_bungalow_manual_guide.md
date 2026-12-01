# Plan 05: Compact Square Hip-Roof Bungalow (30' x 30')

- **Difficulty Tier:** Moderate
- **Reference Archive:** `05_compact_square_hip_bungalow.esk`
- **Target Living/Footprint Area:** ~900 sq ft
- **Stories / Levels:** 1
- **Roof System:** 6/12 Hip Roof (all 4 walls Eave)
- **Object Counts:** 7 walls | 4 rooms | 4 doors | 6 windows | 19 fixtures | 0 stairs | 1 roofs

## Features Exercised
- Full Hip roof generation (4 Eave walls meeting at pyramid/ridge)
- All 5 window types (picture, double_hung, casement, awning, sliding)
- Washer & dryer laundry nook + square shower enclosure + dining set

## Step-by-Step Manual Drawing Instructions

> **Coordinate & Unit Tip:** All dimensions below are in **feet and inches**. Start a **New Project** (`Ctrl+N`), verify **Snap** is enabled, and use the length-entry dialog (`L` while drawing a wall) or ruler readouts to hit exact spans.

### Phase 1: Exterior & Interior Partitions
1. Draw a 30' 0" x 30' 0" exterior square (6" walls).
2. Bisect vertically at x = 16' 0" (4.5" wall), then partition the East half horizontally at y = 12' 0" and y = 19' 0".

### Phase 2: Rooms, Doors & 5 Window Types
1. Create Living/Kitchen, Bedroom 1, Bath, and Bedroom 2 rooms with room numbers 101–104.
2. Place interior doors along the x = 16' 0" wall into Bed 1, Bath, and Bed 2, plus a 36" entry door on the South wall.
3. Place all 5 window types across North, East, and West walls.

### Phase 3: Fixtures & Hip Roof
1. Lay out kitchen appliances/cabinets (NW), dining table + 6 chairs, laundry washer/dryer (West wall), beds, and bath fixtures.
2. Mark all 4 exterior walls as Eave (zero Gables) and generate a 6/12 Hip roof.

## Exact Reference Geometry Schedule

### Rooms
| Room # | Name | Level | Type | Floor Pattern | Area (sq ft) |
| :--- | :--- | :--- | :--- | :--- | ---: |
| 101 | Living / Kitchen | Level 1 | living | wood_plank | 480.0 |
| 102 | Bedroom 1 | Level 1 | bedroom | carpet | 168.0 |
| 103 | Bath | Level 1 | bathroom | tile_grid | 98.0 |
| 104 | Bedroom 2 | Level 1 | bedroom | carpet | 154.0 |

### Walls
| # | Level | Kind | Start | End | Thick | Height | Notes |
| ---: | :--- | :--- | :--- | :--- | ---: | ---: | :--- |
| 1 | Level 1 | Exterior | (0' 0.0", 0' 0.0") | (30' 0.0", 0' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 2 | Level 1 | Exterior | (30' 0.0", 0' 0.0") | (30' 0.0", 30' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 3 | Level 1 | Exterior | (30' 0.0", 30' 0.0") | (0' 0.0", 30' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 4 | Level 1 | Exterior | (0' 0.0", 30' 0.0") | (0' 0.0", 0' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 5 | Level 1 | Interior | (16' 0.0", 0' 0.0") | (16' 0.0", 30' 0.0") | 4.5" | 8' 0.0" | - |
| 6 | Level 1 | Interior | (16' 0.0", 12' 0.0") | (30' 0.0", 12' 0.0") | 4.5" | 8' 0.0" | - |
| 7 | Level 1 | Interior | (16' 0.0", 19' 0.0") | (30' 0.0", 19' 0.0") | 4.5" | 8' 0.0" | - |

### Doors & Windows
| Kind | Subtype | Width | Height | Wall Span |
| :--- | :--- | ---: | ---: | :--- |
| Door | single (left, inswing) | 3' 0.0" | 6' 8.0" | (30' 0.0", 30' 0.0") -> (0' 0.0", 30' 0.0") |
| Door | single (left, inswing) | 2' 8.0" | 6' 8.0" | (16' 0.0", 0' 0.0") -> (16' 0.0", 30' 0.0") |
| Door | single (left, inswing) | 2' 6.0" | 6' 8.0" | (16' 0.0", 0' 0.0") -> (16' 0.0", 30' 0.0") |
| Door | single (right, inswing) | 2' 8.0" | 6' 8.0" | (16' 0.0", 0' 0.0") -> (16' 0.0", 30' 0.0") |
| Window | casement | 3' 0.0" | 3' 0.0" | (0' 0.0", 0' 0.0") -> (30' 0.0", 0' 0.0") |
| Window | double_hung | 3' 0.0" | 4' 0.0" | (0' 0.0", 0' 0.0") -> (30' 0.0", 0' 0.0") |
| Window | casement | 3' 0.0" | 4' 0.0" | (30' 0.0", 0' 0.0") -> (30' 0.0", 30' 0.0") |
| Window | awning | 2' 0.0" | 2' 0.0" | (30' 0.0", 0' 0.0") -> (30' 0.0", 30' 0.0") |
| Window | picture | 4' 0.0" | 4' 0.0" | (30' 0.0", 30' 0.0") -> (0' 0.0", 30' 0.0") |
| Window | sliding | 5' 0.0" | 3' 6.0" | (0' 0.0", 30' 0.0") -> (0' 0.0", 0' 0.0") |

## Manual QA Bug-Hunt Checklist
- [ ] Do all 4 hip lines converge cleanly at the roof peak on a 30' x 30' square?
- [ ] Do the washer and dryer clear the front entry door swing and maintain 30" front clearance?
