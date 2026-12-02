# Plan 11: Curved Sunroom & Patio Residence (36' x 26' + Bow)

- **Difficulty Tier:** Intermediate-Complex
- **Reference Archive:** `11_bay_window_curved_sunroom.esk`
- **Target Living/Footprint Area:** ~1,036 sq ft
- **Stories / Levels:** 1
- **Roof System:** 6/12 Gable Main Roof + 5/12 Conical Sunroom Roof
- **Object Counts:** 8 walls | 5 rooms | 5 doors | 6 windows | 11 fixtures | 0 stairs | 2 roofs

## Features Exercised
- Curved arc wall (Shift+C while drawing) hosting 3 curved-wall windows
- Conical/radial curved-wall roof automatically tessellated over the sunroom bow
- Wide 96" cased frame opening separating main house & curved sunroom
- 2D drafting primitives (Polyline patio, Circle planter, Arc paver border)

## Step-by-Step Manual Drawing Instructions

> **Coordinate & Unit Tip:** All dimensions below are in **feet and inches**. Start a **New Project** (`Ctrl+N`), verify **Snap** is enabled, and use the length-entry dialog (`L` while drawing a wall) or ruler readouts to hit exact spans.

### Phase 1: Main Shell & Curved Sunroom
1. Draw the 36' 0" x 26' 0" rectangular main shell (6" walls).
2. Start a 6" wall on the East exterior wall at (36' 0", 5' 0"), end at (36' 0", 21' 0"), press Shift+C for Curve Mode, and click the bulge at (44' 0", 13' 0") to form an 8' 0" radius arc.

### Phase 2: Rooms, Curved Windows & Primitives
1. Partition the West side into Bed 1, Bath, and Bed 2; add a 96" Frame opening on the East main wall into the Curved Sunroom.
2. Place 3 windows directly along the curved sunroom wall and verify curved cuts in 3D.
3. Draw the SE patio outline with Polylines, plus a Circle and Arc detail.

### Phase 3: Roof & Check
1. Mark main North & South walls as Eave and main West & East header walls as Gable, then generate a 6/12 roof (18" overhang).
2. Select only the curved sunroom arc wall, mark it as Eave, and generate a 5/12 conical roof (12" overhang) over the sunroom.

## Exact Reference Geometry Schedule

### Rooms
| Room # | Name | Level | Type | Floor Pattern | Area (sq ft) |
| :--- | :--- | :--- | :--- | :--- | ---: |
| 101 | Bedroom 1 | Level 1 | bedroom | carpet | 180.0 |
| 102 | Bath | Level 1 | bathroom | tile_grid | 90.0 |
| 103 | Bedroom 2 | Level 1 | bedroom | carpet | 120.0 |
| 104 | Great Room & Kitchen | Level 1 | living | wood_plank | 546.0 |
| 105 | Curved Sunroom | Level 1 | living | tile_herringbone | 99.9 |

### Walls
| # | Level | Kind | Start | End | Thick | Height | Notes |
| ---: | :--- | :--- | :--- | :--- | ---: | ---: | :--- |
| 1 | Level 1 | Exterior | (0' 0.0", 0' 0.0") | (36' 0.0", 0' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 2 | Level 1 | Exterior | (36' 0.0", 0' 0.0") | (36' 0.0", 26' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 3 | Level 1 | Exterior | (36' 0.0", 26' 0.0") | (0' 0.0", 26' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 4 | Level 1 | Exterior | (0' 0.0", 26' 0.0") | (0' 0.0", 0' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 5 | Level 1 | Exterior | (36' 0.0", 5' 0.0") | (36' 0.0", 21' 0.0") | 6.0" | 8' 0.0" | Curved R=8' 0.0", Footer, Hardie Lap Siding |
| 6 | Level 1 | Interior | (15' 0.0", 0' 0.0") | (15' 0.0", 26' 0.0") | 4.5" | 8' 0.0" | - |
| 7 | Level 1 | Interior | (0' 0.0", 12' 0.0") | (15' 0.0", 12' 0.0") | 4.5" | 8' 0.0" | - |
| 8 | Level 1 | Interior | (0' 0.0", 18' 0.0") | (15' 0.0", 18' 0.0") | 4.5" | 8' 0.0" | - |

### Doors & Windows
| Kind | Subtype | Width | Height | Wall Span |
| :--- | :--- | ---: | ---: | :--- |
| Door | single (left, inswing) | 3' 0.0" | 6' 8.0" | (36' 0.0", 26' 0.0") -> (0' 0.0", 26' 0.0") |
| Door | single (left, inswing) | 2' 8.0" | 6' 8.0" | (15' 0.0", 0' 0.0") -> (15' 0.0", 26' 0.0") |
| Door | single (left, inswing) | 2' 6.0" | 6' 8.0" | (15' 0.0", 0' 0.0") -> (15' 0.0", 26' 0.0") |
| Door | single (right, inswing) | 2' 8.0" | 6' 8.0" | (15' 0.0", 0' 0.0") -> (15' 0.0", 26' 0.0") |
| Door | frame (left, inswing) | 8' 0.0" | 7' 0.0" | (36' 0.0", 0' 0.0") -> (36' 0.0", 26' 0.0") |
| Window | double_hung | 4' 0.0" | 4' 0.0" | (0' 0.0", 0' 0.0") -> (36' 0.0", 0' 0.0") |
| Window | casement | 3' 0.0" | 3' 0.0" | (0' 0.0", 0' 0.0") -> (36' 0.0", 0' 0.0") |
| Window | double_hung | 3' 6.0" | 4' 0.0" | (0' 0.0", 26' 0.0") -> (0' 0.0", 0' 0.0") |
| Window | casement | 3' 0.0" | 4' 6.0" | (36' 0.0", 5' 0.0") -> (36' 0.0", 21' 0.0") |
| Window | picture | 4' 0.0" | 4' 6.0" | (36' 0.0", 5' 0.0") -> (36' 0.0", 21' 0.0") |
| Window | casement | 3' 0.0" | 4' 6.0" | (36' 0.0", 5' 0.0") -> (36' 0.0", 21' 0.0") |

## Manual QA Bug-Hunt Checklist
- [ ] Do all 3 windows follow the curved wall tangent and cut clean curved openings in 3D?
- [ ] Does the curved sunroom room polygon align cleanly with the arc wall?
- [ ] Does the 5/12 conical sunroom roof cleanly cover the curved sunroom bay in both 2D and 3D?
