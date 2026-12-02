# Plan 10: Accessible In-Law ADU Suite (32' x 24')

- **Difficulty Tier:** Moderate
- **Reference Archive:** `10_accessible_inlaw_adu_suite.esk`
- **Target Living/Footprint Area:** ~768 sq ft
- **Stories / Levels:** 1
- **Roof System:** 6/12 Hip Roof (18" overhangs)
- **Object Counts:** 6 walls | 3 rooms | 3 doors | 4 windows | 11 fixtures | 0 stairs | 1 roofs

## Features Exercised
- 36" accessible frame cased opening + 36" pocket door
- Pedestal sink + roll-in square shower + ObjectGroup furniture grouping
- Custom object names and comments round-trip

## Step-by-Step Manual Drawing Instructions

> **Coordinate & Unit Tip:** All dimensions below are in **feet and inches**. Start a **New Project** (`Ctrl+N`), verify **Snap** is enabled, and use the length-entry dialog (`L` while drawing a wall) or ruler readouts to hit exact spans.

### Phase 1: Perimeter & Dividers
1. Draw a 32' 0" x 24' 0" exterior rectangle (6" walls), split vertically at x = 18' 0" and horizontally at y = 13' 0" on the East side.

### Phase 2: Accessible Openings & Grouping
1. Place a 36" Frame cased opening into the Bedroom and a 36" Pocket Door into the Accessible Bath.
2. Place Sofa, Armchair, and Coffee Table in the Living area, select all three, and Group them (Ctrl+G).
3. Set a custom name and comment on the Sofa in the Properties Dock.

### Phase 3: Bath & Hip Roof
1. Place Square Shower, Toilet, and Pedestal Sink in the Accessible Bath, then solve a 6/12 Hip roof.

## Exact Reference Geometry Schedule

### Rooms
| Room # | Name | Level | Type | Floor Pattern | Area (sq ft) |
| :--- | :--- | :--- | :--- | :--- | ---: |
| 101 | Living / Kitchen | Level 1 | living | wood_plank | 432.0 |
| 102 | Bedroom | Level 1 | bedroom | wood_plank | 182.0 |
| 103 | Accessible Bath | Level 1 | bathroom | tile_grid | 154.0 |

### Walls
| # | Level | Kind | Start | End | Thick | Height | Notes |
| ---: | :--- | :--- | :--- | :--- | ---: | ---: | :--- |
| 1 | Level 1 | Exterior | (0' 0.0", 0' 0.0") | (32' 0.0", 0' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 2 | Level 1 | Exterior | (32' 0.0", 0' 0.0") | (32' 0.0", 24' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 3 | Level 1 | Exterior | (32' 0.0", 24' 0.0") | (0' 0.0", 24' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 4 | Level 1 | Exterior | (0' 0.0", 24' 0.0") | (0' 0.0", 0' 0.0") | 6.0" | 8' 0.0" | Footer, Hardie Lap Siding |
| 5 | Level 1 | Interior | (18' 0.0", 0' 0.0") | (18' 0.0", 24' 0.0") | 4.5" | 8' 0.0" | - |
| 6 | Level 1 | Interior | (18' 0.0", 13' 0.0") | (32' 0.0", 13' 0.0") | 4.5" | 8' 0.0" | - |

### Doors & Windows
| Kind | Subtype | Width | Height | Wall Span |
| :--- | :--- | ---: | ---: | :--- |
| Door | single (left, inswing) | 3' 0.0" | 6' 8.0" | (32' 0.0", 24' 0.0") -> (0' 0.0", 24' 0.0") |
| Door | frame (left, inswing) | 3' 0.0" | 6' 8.0" | (18' 0.0", 0' 0.0") -> (18' 0.0", 24' 0.0") |
| Door | pocket (left, inswing) | 3' 0.0" | 6' 8.0" | (18' 0.0", 0' 0.0") -> (18' 0.0", 24' 0.0") |
| Window | casement | 3' 0.0" | 3' 0.0" | (0' 0.0", 0' 0.0") -> (32' 0.0", 0' 0.0") |
| Window | double_hung | 4' 0.0" | 4' 0.0" | (0' 0.0", 0' 0.0") -> (32' 0.0", 0' 0.0") |
| Window | casement | 4' 0.0" | 4' 0.0" | (0' 0.0", 0' 0.0") -> (32' 0.0", 0' 0.0") |
| Window | sliding | 5' 0.0" | 4' 0.0" | (0' 0.0", 24' 0.0") -> (0' 0.0", 0' 0.0") |

## Manual QA Bug-Hunt Checklist
- [ ] Does dragging or rotating the grouped Living Seating Group move all 3 items together cleanly?
- [ ] Do custom names and comments survive Save -> Close -> Open .esk?
