# Plan 14: 2-Story 3-Bed with Attached Garage & L-Stair (36'x26' + 20'x22')

- **Difficulty Tier:** Intermediate-Complex
- **Reference Archive:** `14_two_story_attached_garage_hip.esk`
- **Target Living/Footprint Area:** ~2,312 sq ft
- **Stories / Levels:** 2
- **Roof System:** Dual Roofs: L1 Garage 5/12 Gable + L2 Main 6/12 Hip
- **Object Counts:** 18 walls | 8 rooms | 8 doors | 5 windows | 15 fixtures | 1 stairs | 2 roofs

## Features Exercised
- Dual independent roofs across Level 1 (Garage) and Level 2 (Main House)
- L-shaped staircase with flat landing + Level 2 cutout
- Attached slab garage sharing a split exterior wall with main house

## Step-by-Step Manual Drawing Instructions

> **Coordinate & Unit Tip:** All dimensions below are in **feet and inches**. Start a **New Project** (`Ctrl+N`), verify **Snap** is enabled, and use the length-entry dialog (`L` while drawing a wall) or ruler readouts to hit exact spans.

### Phase 1: Level 1 Main + Attached Garage
1. Draw the 36' 0" x 26' 0" main perimeter, split its East wall at y = 4' 0" to match the garage corner, and attach a 20' 0" x 22' 0" slab garage on the East.
2. Place the L-shaped Staircase (14 steps, left turn after step 7) against the NW exterior corner, plus Kitchen, Mudroom/Laundry, and 16' Garage Door.
3. On Level 1, mark North & South garage walls as Eave and East & shared West walls as Gable to generate a 5/12 Gable roof that pitches away from the 2-story house.

### Phase 2: Level 2 & Hip Roof
1. On Level 2, draw the 36' 0" x 26' 0" shell above the main house, partition Primary Suite + 2 Bedrooms keeping furniture clear of the stair cutout, and generate a 6/12 Hip roof over all 4 Level 2 walls.

## Exact Reference Geometry Schedule

### Rooms
| Room # | Name | Level | Type | Floor Pattern | Area (sq ft) |
| :--- | :--- | :--- | :--- | :--- | ---: |
| 101 | Living & Dining | Level 1 | living | wood_plank | 520.0 |
| 102 | Kitchen | Level 1 | kitchen | tile_grid | 208.0 |
| 103 | Mudroom & Half Bath | Level 1 | bathroom | tile_hex | 208.0 |
| 104 | 2-Car Garage | Level 1 | garage (Slab) | concrete | 440.0 |
| 201 | Upper Hall & Primary Bedroom | Level 2 | bedroom | wood_plank | 288.0 |
| 202 | Primary Bath | Level 2 | bathroom | tile_grid | 180.0 |
| 203 | Bedroom 2 | Level 2 | bedroom | carpet | 234.0 |
| 204 | Bedroom 3 | Level 2 | bedroom | carpet | 234.0 |

### Walls
| # | Level | Kind | Start | End | Thick | Height | Notes |
| ---: | :--- | :--- | :--- | :--- | ---: | ---: | :--- |
| 1 | Level 1 | Exterior | (0' 0.0", 0' 0.0") | (36' 0.0", 0' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 2 | Level 1 | Exterior | (36' 0.0", 0' 0.0") | (36' 0.0", 4' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 3 | Level 1 | Exterior | (36' 0.0", 4' 0.0") | (36' 0.0", 26' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 4 | Level 1 | Exterior | (36' 0.0", 26' 0.0") | (0' 0.0", 26' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 5 | Level 1 | Exterior | (0' 0.0", 26' 0.0") | (0' 0.0", 0' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 6 | Level 1 | Exterior | (36' 0.0", 4' 0.0") | (56' 0.0", 4' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 7 | Level 1 | Exterior | (56' 0.0", 4' 0.0") | (56' 0.0", 26' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 8 | Level 1 | Exterior | (56' 0.0", 26' 0.0") | (36' 0.0", 26' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 9 | Level 1 | Interior | (20' 0.0", 0' 0.0") | (20' 0.0", 13' 0.0") | 4.5" | 8' 0.0" | - |
| 10 | Level 1 | Interior | (20' 0.0", 13' 0.0") | (36' 0.0", 13' 0.0") | 4.5" | 8' 0.0" | - |
| 11 | Level 1 | Interior | (20' 0.0", 13' 0.0") | (20' 0.0", 26' 0.0") | 4.5" | 8' 0.0" | - |
| 12 | Level 2 | Exterior | (0' 0.0", 0' 0.0") | (36' 0.0", 0' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 13 | Level 2 | Exterior | (36' 0.0", 0' 0.0") | (36' 0.0", 26' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 14 | Level 2 | Exterior | (36' 0.0", 26' 0.0") | (0' 0.0", 26' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 15 | Level 2 | Exterior | (0' 0.0", 26' 0.0") | (0' 0.0", 0' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 16 | Level 2 | Interior | (18' 0.0", 0' 0.0") | (18' 0.0", 26' 0.0") | 4.5" | 8' 0.0" | - |
| 17 | Level 2 | Interior | (18' 0.0", 13' 0.0") | (36' 0.0", 13' 0.0") | 4.5" | 8' 0.0" | - |
| 18 | Level 2 | Interior | (0' 0.0", 16' 0.0") | (18' 0.0", 16' 0.0") | 4.5" | 8' 0.0" | - |

### Doors & Windows
| Kind | Subtype | Width | Height | Wall Span |
| :--- | :--- | ---: | ---: | :--- |
| Door | single (left, inswing) | 3' 0.0" | 6' 8.0" | (36' 0.0", 26' 0.0") -> (0' 0.0", 26' 0.0") |
| Door | frame (left, inswing) | 5' 0.0" | 6' 8.0" | (20' 0.0", 0' 0.0") -> (20' 0.0", 13' 0.0") |
| Door | single (right, inswing) | 2' 8.0" | 6' 8.0" | (20' 0.0", 13' 0.0") -> (20' 0.0", 26' 0.0") |
| Door | single (left, inswing) | 2' 10.0" | 6' 8.0" | (36' 0.0", 4' 0.0") -> (36' 0.0", 26' 0.0") |
| Door | garage (left, inswing) | 16' 0.0" | 7' 0.0" | (56' 0.0", 26' 0.0") -> (36' 0.0", 26' 0.0") |
| Door | single (left, inswing) | 2' 6.0" | 6' 8.0" | (0' 0.0", 16' 0.0") -> (18' 0.0", 16' 0.0") |
| Door | single (left, inswing) | 2' 8.0" | 6' 8.0" | (18' 0.0", 0' 0.0") -> (18' 0.0", 26' 0.0") |
| Door | single (right, inswing) | 2' 8.0" | 6' 8.0" | (18' 0.0", 0' 0.0") -> (18' 0.0", 26' 0.0") |
| Window | picture | 6' 0.0" | 4' 0.0" | (0' 0.0", 0' 0.0") -> (36' 0.0", 0' 0.0") |
| Window | casement | 3' 0.0" | 3' 0.0" | (0' 0.0", 0' 0.0") -> (36' 0.0", 0' 0.0") |
| Window | double_hung | 4' 0.0" | 4' 0.0" | (0' 0.0", 26' 0.0") -> (0' 0.0", 0' 0.0") |
| Window | double_hung | 4' 0.0" | 4' 0.0" | (0' 0.0", 0' 0.0") -> (36' 0.0", 0' 0.0") |
| Window | double_hung | 4' 0.0" | 4' 0.0" | (36' 0.0", 26' 0.0") -> (0' 0.0", 26' 0.0") |

## Manual QA Bug-Hunt Checklist
- [ ] Does the Level 1 garage gable roof shed North/South away from the 2-story house wall without overhanging into Level 2?
- [ ] Does the L-shaped stair landing fit cleanly without clipping Level 1 or Level 2 walls or overlapping Level 2 furniture?
