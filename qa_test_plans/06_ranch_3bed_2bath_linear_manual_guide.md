# Plan 06: Split-Bedroom 3-Bed 2-Bath Ranch (48' x 30')

- **Difficulty Tier:** Moderate
- **Reference Archive:** `06_ranch_3bed_2bath_linear.esk`
- **Target Living/Footprint Area:** ~1,440 sq ft
- **Stories / Levels:** 1
- **Roof System:** 6/12 Gable Roof (18" overhangs)
- **Object Counts:** 9 walls | 6 rooms | 6 doors | 6 windows | 19 fixtures | 0 stairs | 1 roofs

## Features Exercised
- Primary Bedroom / Primary Bath direct-access validation
- Corner Base + Corner Upper cabinets + Island clearance checks
- Double Bath Vanity + split-wing multi-room partitioning

## Step-by-Step Manual Drawing Instructions

> **Coordinate & Unit Tip:** All dimensions below are in **feet and inches**. Start a **New Project** (`Ctrl+N`), verify **Snap** is enabled, and use the length-entry dialog (`L` while drawing a wall) or ruler readouts to hit exact spans.

### Phase 1: Shell & Wing Partitions
1. Draw a 48' 0" x 30' 0" closed exterior loop (6" walls).
2. Bisect at x = 15' 0" (West wing) and x = 33' 0" (East wing) with 4.5" interior walls.
3. Split the West wing at y = 18' 0" (Primary Bed / Primary Bath) and the East wing at y = 13' 0" and y = 19' 0".

### Phase 2: Rooms, Doors & L-Kitchen
1. Create all 6 rooms; make sure Primary Bedroom connects directly to Primary Bath via a 30" door.
2. Place a Corner Base & Corner Upper cabinet in the NE corner of the Great Room, then snap sink, dishwasher, range, and refrigerator flush to them.
3. Place a Kitchen Island centered at (24' 2", 7' 8") maintaining >= 3' 0" walkways on all sides.

### Phase 3: Bathrooms, Roof & Annotations
1. Place double vanity, tub, and toilet in Primary Bath, plus tub/vanity/toilet in Hall Bath.
2. Generate a 6/12 Gable roof, add segmented exterior Dimension Chain and Kitchen Island Leader.

## Exact Reference Geometry Schedule

### Rooms
| Room # | Name | Level | Type | Floor Pattern | Area (sq ft) |
| :--- | :--- | :--- | :--- | :--- | ---: |
| 101 | Primary Bedroom | Level 1 | bedroom | carpet | 270.0 |
| 102 | Primary Bath | Level 1 | bathroom | tile_grid | 180.0 |
| 103 | Great Room & Kitchen | Level 1 | living | wood_plank | 540.0 |
| 104 | Bedroom 2 | Level 1 | bedroom | carpet | 195.0 |
| 105 | Hall Bath | Level 1 | bathroom | tile_grid | 90.0 |
| 106 | Bedroom 3 | Level 1 | bedroom | carpet | 165.0 |

### Walls
| # | Level | Kind | Start | End | Thick | Height | Notes |
| ---: | :--- | :--- | :--- | :--- | ---: | ---: | :--- |
| 1 | Level 1 | Exterior | (0' 0.0", 0' 0.0") | (48' 0.0", 0' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 2 | Level 1 | Exterior | (48' 0.0", 0' 0.0") | (48' 0.0", 30' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 3 | Level 1 | Exterior | (48' 0.0", 30' 0.0") | (0' 0.0", 30' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 4 | Level 1 | Exterior | (0' 0.0", 30' 0.0") | (0' 0.0", 0' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 5 | Level 1 | Interior | (15' 0.0", 0' 0.0") | (15' 0.0", 30' 0.0") | 4.5" | 8' 0.0" | - |
| 6 | Level 1 | Interior | (0' 0.0", 18' 0.0") | (15' 0.0", 18' 0.0") | 4.5" | 8' 0.0" | - |
| 7 | Level 1 | Interior | (33' 0.0", 0' 0.0") | (33' 0.0", 30' 0.0") | 4.5" | 8' 0.0" | - |
| 8 | Level 1 | Interior | (33' 0.0", 13' 0.0") | (48' 0.0", 13' 0.0") | 4.5" | 8' 0.0" | - |
| 9 | Level 1 | Interior | (33' 0.0", 19' 0.0") | (48' 0.0", 19' 0.0") | 4.5" | 8' 0.0" | - |

### Doors & Windows
| Kind | Subtype | Width | Height | Wall Span |
| :--- | :--- | ---: | ---: | :--- |
| Door | single (left, inswing) | 3' 0.0" | 6' 8.0" | (48' 0.0", 30' 0.0") -> (0' 0.0", 30' 0.0") |
| Door | single (right, inswing) | 2' 8.0" | 6' 8.0" | (15' 0.0", 0' 0.0") -> (15' 0.0", 30' 0.0") |
| Door | single (left, inswing) | 2' 6.0" | 6' 8.0" | (0' 0.0", 18' 0.0") -> (15' 0.0", 18' 0.0") |
| Door | single (left, inswing) | 2' 8.0" | 6' 8.0" | (33' 0.0", 0' 0.0") -> (33' 0.0", 30' 0.0") |
| Door | single (left, inswing) | 2' 6.0" | 6' 8.0" | (33' 0.0", 0' 0.0") -> (33' 0.0", 30' 0.0") |
| Door | single (right, inswing) | 2' 8.0" | 6' 8.0" | (33' 0.0", 0' 0.0") -> (33' 0.0", 30' 0.0") |
| Window | double_hung | 4' 0.0" | 4' 0.0" | (0' 0.0", 0' 0.0") -> (48' 0.0", 0' 0.0") |
| Window | casement | 3' 0.0" | 3' 0.0" | (0' 0.0", 0' 0.0") -> (48' 0.0", 0' 0.0") |
| Window | double_hung | 4' 0.0" | 4' 0.0" | (0' 0.0", 0' 0.0") -> (48' 0.0", 0' 0.0") |
| Window | double_hung | 4' 0.0" | 4' 0.0" | (48' 0.0", 30' 0.0") -> (0' 0.0", 30' 0.0") |
| Window | casement | 3' 0.0" | 4' 0.0" | (0' 0.0", 30' 0.0") -> (0' 0.0", 0' 0.0") |
| Window | awning | 2' 6.0" | 2' 0.0" | (48' 0.0", 0' 0.0") -> (48' 0.0", 30' 0.0") |

## Manual QA Bug-Hunt Checklist
- [ ] Does the corner cabinet snap into the NE inside corner of the Great Room?
- [ ] Does the Primary Bath pass the direct-access-from-Primary-Bedroom design check?
