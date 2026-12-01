# Plan 12: Cathedral Sloped-Wall Mountain Chalet (40' x 30')

- **Difficulty Tier:** Intermediate-Complex
- **Reference Archive:** `12_cathedral_sloped_wall_chalet.esk`
- **Target Living/Footprint Area:** ~1,200 sq ft
- **Stories / Levels:** 1
- **Roof System:** 10/12 Steep Chalet Gable Roof (24" overhangs)
- **Object Counts:** 10 walls | 4 rooms | 4 doors | 4 windows | 16 fixtures | 0 stairs | 1 roofs

## Features Exercised
- Sloped walls (height 8' 0" -> height_at_end 20' 6") matched to 10/12 roof ridge
- Cathedral ceiling (ceiling_type='cathedral') pitched along overlying roof planes in 3D
- Steep 10/12 gable roof & Stone Veneer exterior finish
- Split-wall roof generation across collinear gable segments

## Step-by-Step Manual Drawing Instructions

> **Coordinate & Unit Tip:** All dimensions below are in **feet and inches**. Start a **New Project** (`Ctrl+N`), verify **Snap** is enabled, and use the length-entry dialog (`L` while drawing a wall) or ruler readouts to hit exact spans.

### Phase 1: Perimeter & Split Sloped Walls
1. Draw a 40' 0" x 30' 0" exterior shell (6" walls, Stone Veneer finish).
2. Select West and East walls and use Split Wall to divide each at midpoint y = 15' 0".
3. In Properties Dock, set Start Height = 8' 0" and End Height = 20' 6" (or vice versa) so both halves slope at 10/12 up to the ridge.

### Phase 2: Vaulted Divider & Chalet Layout
1. Draw the interior divider at x = 24' 0" split at y = 15' 0" with matching sloped heights (8' 0" -> 20' 6").
2. Add East bedroom/bath horizontal partitions and rooms, set Vaulted Great Room Ceiling Type to Cathedral (Follow Roof), and place double entry door, tall picture windows, and furnishings.

### Phase 3: Steep 10/12 Roof
1. Mark North & South walls as Eave and all 4 West/East gable segments as Gable; generate a 10/12 roof with 24" overhangs.

## Exact Reference Geometry Schedule

### Rooms
| Room # | Name | Level | Type | Floor Pattern | Area (sq ft) |
| :--- | :--- | :--- | :--- | :--- | ---: |
| 101 | Vaulted Great Room | Level 1 | living | wood_plank | 720.0 |
| 102 | Bedroom 1 | Level 1 | bedroom | carpet | 192.0 |
| 103 | Bath | Level 1 | bathroom | tile_grid | 96.0 |
| 104 | Bedroom 2 | Level 1 | bedroom | carpet | 192.0 |

### Walls
| # | Level | Kind | Start | End | Thick | Height | Notes |
| ---: | :--- | :--- | :--- | :--- | ---: | ---: | :--- |
| 1 | Level 1 | Exterior | (0' 0.0", 0' 0.0") | (40' 0.0", 0' 0.0") | 6.0" | 8' 0.0" | Footer, Stone Veneer |
| 2 | Level 1 | Exterior | (40' 0.0", 0' 0.0") | (40' 0.0", 15' 0.0") | 6.0" | 8' 0.0" -> 20' 6.0" | Footer, Stone Veneer |
| 3 | Level 1 | Exterior | (40' 0.0", 15' 0.0") | (40' 0.0", 30' 0.0") | 6.0" | 20' 6.0" -> 8' 0.0" | Footer, Stone Veneer |
| 4 | Level 1 | Exterior | (40' 0.0", 30' 0.0") | (0' 0.0", 30' 0.0") | 6.0" | 8' 0.0" | Footer, Stone Veneer |
| 5 | Level 1 | Exterior | (0' 0.0", 30' 0.0") | (0' 0.0", 15' 0.0") | 6.0" | 8' 0.0" -> 20' 6.0" | Footer, Stone Veneer |
| 6 | Level 1 | Exterior | (0' 0.0", 15' 0.0") | (0' 0.0", 0' 0.0") | 6.0" | 20' 6.0" -> 8' 0.0" | Footer, Stone Veneer |
| 7 | Level 1 | Interior | (24' 0.0", 0' 0.0") | (24' 0.0", 15' 0.0") | 4.5" | 8' 0.0" -> 20' 6.0" | - |
| 8 | Level 1 | Interior | (24' 0.0", 15' 0.0") | (24' 0.0", 30' 0.0") | 4.5" | 20' 6.0" -> 8' 0.0" | - |
| 9 | Level 1 | Interior | (24' 0.0", 12' 0.0") | (40' 0.0", 12' 0.0") | 4.5" | 8' 0.0" | - |
| 10 | Level 1 | Interior | (24' 0.0", 18' 0.0") | (40' 0.0", 18' 0.0") | 4.5" | 8' 0.0" | - |

### Doors & Windows
| Kind | Subtype | Width | Height | Wall Span |
| :--- | :--- | ---: | ---: | :--- |
| Door | double (left, inswing) | 5' 0.0" | 6' 8.0" | (40' 0.0", 30' 0.0") -> (0' 0.0", 30' 0.0") |
| Door | single (left, inswing) | 2' 8.0" | 6' 8.0" | (24' 0.0", 0' 0.0") -> (24' 0.0", 15' 0.0") |
| Door | single (left, inswing) | 2' 6.0" | 6' 8.0" | (24' 0.0", 15' 0.0") -> (24' 0.0", 30' 0.0") |
| Door | single (right, inswing) | 2' 8.0" | 6' 8.0" | (24' 0.0", 15' 0.0") -> (24' 0.0", 30' 0.0") |
| Window | casement | 3' 0.0" | 3' 0.0" | (0' 0.0", 0' 0.0") -> (40' 0.0", 0' 0.0") |
| Window | picture | 6' 0.0" | 4' 0.0" | (0' 0.0", 0' 0.0") -> (40' 0.0", 0' 0.0") |
| Window | picture | 4' 0.0" | 5' 0.0" | (0' 0.0", 15' 0.0") -> (0' 0.0", 0' 0.0") |
| Window | picture | 4' 0.0" | 5' 0.0" | (0' 0.0", 30' 0.0") -> (0' 0.0", 15' 0.0") |

## Manual QA Bug-Hunt Checklist
- [ ] Do the sloped wall triangles meet the 10/12 roof peak cleanly at 20' 6" without pitch mismatch?
- [ ] Does the cathedral ceiling pitch cleanly beneath the roof slopes without protruding outside?
- [ ] Does the roof solver treat the two split gable segments per side as valid gable ends?
