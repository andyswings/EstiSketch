# Plan 15: T-Shaped Farmhouse with Cross-Gable & Porch (52' x 42')

- **Difficulty Tier:** Intermediate-Complex
- **Reference Archive:** `15_t_shaped_farmhouse_porch.esk`
- **Target Living/Footprint Area:** ~1,480 sq ft
- **Stories / Levels:** 1
- **Roof System:** 7/12 Cross-Gable T-Roof (3 gables + 2 valleys)
- **Object Counts:** 12 walls | 6 rooms | 5 doors | 3 windows | 21 fixtures | 0 stairs | 1 roofs

## Features Exercised
- 8-vertex T-shaped footprint + cross-gable roof with 3 gable ends & 2 valleys
- Polyline front porch outline, segmented dimension chain & leader callout

## Step-by-Step Manual Drawing Instructions

> **Coordinate & Unit Tip:** All dimensions below are in **feet and inches**. Start a **New Project** (`Ctrl+N`), verify **Snap** is enabled, and use the length-entry dialog (`L` while drawing a wall) or ruler readouts to hit exact spans.

### Phase 1: T-Perimeter & Wing Partitions
1. Draw the 8-wall T-shaped exterior perimeter: 52' 0" wide top bar (20' deep) with centered 20' 0" x 22' 0" front Great Room stem.
2. Partition West Primary Suite and East Bedroom/Bath wings using 4.5" interior walls.

### Phase 2: Porch, Annotations & Cross-Gable Roof
1. Add the 20' 0" x 6' 0" front porch outline using Polylines and label it with a Leader Callout.
2. Mark West, East, and South-stem exterior walls as Gable, the other 5 as Eave, and solve a 7/12 roof.

## Exact Reference Geometry Schedule

### Rooms
| Room # | Name | Level | Type | Floor Pattern | Area (sq ft) |
| :--- | :--- | :--- | :--- | :--- | ---: |
| 101 | Primary Bedroom | Level 1 | bedroom | wood_plank | 192.0 |
| 102 | Primary Bath | Level 1 | bathroom | tile_grid | 128.0 |
| 103 | Kitchen & Dining | Level 1 | kitchen | wood_plank | 400.0 |
| 104 | Great Room | Level 1 | living | wood_plank | 440.0 |
| 105 | Bedroom 2 | Level 1 | bedroom | carpet | 192.0 |
| 106 | Hall Bath | Level 1 | bathroom | tile_grid | 128.0 |

### Walls
| # | Level | Kind | Start | End | Thick | Height | Notes |
| ---: | :--- | :--- | :--- | :--- | ---: | ---: | :--- |
| 1 | Level 1 | Exterior | (0' 0.0", 0' 0.0") | (52' 0.0", 0' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 2 | Level 1 | Exterior | (52' 0.0", 0' 0.0") | (52' 0.0", 20' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 3 | Level 1 | Exterior | (52' 0.0", 20' 0.0") | (36' 0.0", 20' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 4 | Level 1 | Exterior | (36' 0.0", 20' 0.0") | (36' 0.0", 42' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 5 | Level 1 | Exterior | (36' 0.0", 42' 0.0") | (16' 0.0", 42' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 6 | Level 1 | Exterior | (16' 0.0", 42' 0.0") | (16' 0.0", 20' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 7 | Level 1 | Exterior | (16' 0.0", 20' 0.0") | (0' 0.0", 20' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 8 | Level 1 | Exterior | (0' 0.0", 20' 0.0") | (0' 0.0", 0' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 9 | Level 1 | Interior | (16' 0.0", 0' 0.0") | (16' 0.0", 20' 0.0") | 4.5" | 8' 0.0" | - |
| 10 | Level 1 | Interior | (36' 0.0", 0' 0.0") | (36' 0.0", 20' 0.0") | 4.5" | 8' 0.0" | - |
| 11 | Level 1 | Interior | (0' 0.0", 12' 0.0") | (16' 0.0", 12' 0.0") | 4.5" | 8' 0.0" | - |
| 12 | Level 1 | Interior | (36' 0.0", 12' 0.0") | (52' 0.0", 12' 0.0") | 4.5" | 8' 0.0" | - |

### Doors & Windows
| Kind | Subtype | Width | Height | Wall Span |
| :--- | :--- | ---: | ---: | :--- |
| Door | double (left, inswing) | 5' 0.0" | 6' 8.0" | (36' 0.0", 42' 0.0") -> (16' 0.0", 42' 0.0") |
| Door | single (left, inswing) | 2' 8.0" | 6' 8.0" | (16' 0.0", 0' 0.0") -> (16' 0.0", 20' 0.0") |
| Door | single (left, inswing) | 2' 6.0" | 6' 8.0" | (0' 0.0", 12' 0.0") -> (16' 0.0", 12' 0.0") |
| Door | single (right, inswing) | 2' 8.0" | 6' 8.0" | (36' 0.0", 0' 0.0") -> (36' 0.0", 20' 0.0") |
| Door | single (right, inswing) | 2' 6.0" | 6' 8.0" | (36' 0.0", 0' 0.0") -> (36' 0.0", 20' 0.0") |
| Window | casement | 3' 0.0" | 3' 0.0" | (0' 0.0", 0' 0.0") -> (52' 0.0", 0' 0.0") |
| Window | double_hung | 4' 0.0" | 4' 0.0" | (36' 0.0", 20' 0.0") -> (36' 0.0", 42' 0.0") |
| Window | double_hung | 4' 0.0" | 4' 0.0" | (16' 0.0", 42' 0.0") -> (16' 0.0", 20' 0.0") |

## Manual QA Bug-Hunt Checklist
- [ ] Do the 3 gable ridges meet cleanly at the T-junction with two symmetrical valleys?
