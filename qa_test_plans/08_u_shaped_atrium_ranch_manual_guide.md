# Plan 08: U-Shaped Brick Atrium Ranch (48' x 34')

- **Difficulty Tier:** Moderate
- **Reference Archive:** `08_u_shaped_atrium_ranch.esk`
- **Target Living/Footprint Area:** ~1,620 sq ft
- **Stories / Levels:** 1
- **Roof System:** 6/12 U-Shaped Multi-Wing Hip Roof
- **Object Counts:** 12 walls | 5 rooms | 5 doors | 4 windows | 10 fixtures | 0 stairs | 1 roofs

## Features Exercised
- 8-vertex concave U-shaped exterior loop with brick exterior finish
- Multi-wing straight-skeleton / hip roof generation on U-footprint
- Per-side wall color customization & multi-wing room layout

## Step-by-Step Manual Drawing Instructions

> **Coordinate & Unit Tip:** All dimensions below are in **feet and inches**. Start a **New Project** (`Ctrl+N`), verify **Snap** is enabled, and use the length-entry dialog (`L` while drawing a wall) or ruler readouts to hit exact spans.

### Phase 1: 8-Vertex U-Perimeter
1. Draw the 8-wall U-shaped exterior loop: top 48' 0" wide, two 15' 0" x 16' 0" South wings framing an 18' 0" x 16' 0" center courtyard.
2. Select exterior walls and set Exterior Finish to 'Brick'.

### Phase 2: Wing Dividers & Rooms
1. Add 4.5" interior walls across the two courtyard corners (x=15', x=33', y=18') to create Primary Suite, Atrium Living/Kitchen, Guest Suite, and Den.

### Phase 3: Openings, Fixtures & U-Hip Roof
1. Place the 72" sliding glass door overlooking the center courtyard plus windows and furniture.
2. Mark all 8 exterior walls as Eave and solve the U-shaped 6/12 Hip roof.

## Exact Reference Geometry Schedule

### Rooms
| Room # | Name | Level | Type | Floor Pattern | Area (sq ft) |
| :--- | :--- | :--- | :--- | :--- | ---: |
| 101 | Primary Bedroom | Level 1 | bedroom | carpet | 270.0 |
| 102 | Primary Bath | Level 1 | bathroom | tile_hex | 240.0 |
| 103 | Atrium Living & Kitchen | Level 1 | living | wood_plank | 324.0 |
| 104 | Guest Suite | Level 1 | bedroom | carpet | 270.0 |
| 105 | Den / Study | Level 1 | office | wood_plank | 240.0 |

### Walls
| # | Level | Kind | Start | End | Thick | Height | Notes |
| ---: | :--- | :--- | :--- | :--- | ---: | ---: | :--- |
| 1 | Level 1 | Exterior | (0' 0.0", 0' 0.0") | (48' 0.0", 0' 0.0") | 6.0" | 8' 0.0" | Footer, Brick |
| 2 | Level 1 | Exterior | (48' 0.0", 0' 0.0") | (48' 0.0", 34' 0.0") | 6.0" | 8' 0.0" | Footer, Brick |
| 3 | Level 1 | Exterior | (48' 0.0", 34' 0.0") | (33' 0.0", 34' 0.0") | 6.0" | 8' 0.0" | Footer, Brick |
| 4 | Level 1 | Exterior | (33' 0.0", 34' 0.0") | (33' 0.0", 18' 0.0") | 6.0" | 8' 0.0" | Footer, Brick |
| 5 | Level 1 | Exterior | (33' 0.0", 18' 0.0") | (15' 0.0", 18' 0.0") | 6.0" | 8' 0.0" | Footer, Brick |
| 6 | Level 1 | Exterior | (15' 0.0", 18' 0.0") | (15' 0.0", 34' 0.0") | 6.0" | 8' 0.0" | Footer, Brick |
| 7 | Level 1 | Exterior | (15' 0.0", 34' 0.0") | (0' 0.0", 34' 0.0") | 6.0" | 8' 0.0" | Footer, Brick |
| 8 | Level 1 | Exterior | (0' 0.0", 34' 0.0") | (0' 0.0", 0' 0.0") | 6.0" | 8' 0.0" | Footer, Brick |
| 9 | Level 1 | Interior | (15' 0.0", 0' 0.0") | (15' 0.0", 18' 0.0") | 4.5" | 8' 0.0" | - |
| 10 | Level 1 | Interior | (33' 0.0", 0' 0.0") | (33' 0.0", 18' 0.0") | 4.5" | 8' 0.0" | - |
| 11 | Level 1 | Interior | (0' 0.0", 18' 0.0") | (15' 0.0", 18' 0.0") | 4.5" | 8' 0.0" | - |
| 12 | Level 1 | Interior | (33' 0.0", 18' 0.0") | (48' 0.0", 18' 0.0") | 4.5" | 8' 0.0" | - |

### Doors & Windows
| Kind | Subtype | Width | Height | Wall Span |
| :--- | :--- | ---: | ---: | :--- |
| Door | sliding (left, inswing) | 6' 0.0" | 6' 8.0" | (33' 0.0", 18' 0.0") -> (15' 0.0", 18' 0.0") |
| Door | single (right, inswing) | 2' 8.0" | 6' 8.0" | (15' 0.0", 0' 0.0") -> (15' 0.0", 18' 0.0") |
| Door | single (left, inswing) | 2' 6.0" | 6' 8.0" | (0' 0.0", 18' 0.0") -> (15' 0.0", 18' 0.0") |
| Door | single (left, inswing) | 2' 8.0" | 6' 8.0" | (33' 0.0", 0' 0.0") -> (33' 0.0", 18' 0.0") |
| Door | single (left, inswing) | 2' 8.0" | 6' 8.0" | (33' 0.0", 18' 0.0") -> (48' 0.0", 18' 0.0") |
| Window | double_hung | 4' 0.0" | 4' 0.0" | (0' 0.0", 0' 0.0") -> (48' 0.0", 0' 0.0") |
| Window | casement | 3' 0.0" | 3' 0.0" | (0' 0.0", 0' 0.0") -> (48' 0.0", 0' 0.0") |
| Window | double_hung | 4' 0.0" | 4' 0.0" | (0' 0.0", 0' 0.0") -> (48' 0.0", 0' 0.0") |
| Window | casement | 4' 0.0" | 4' 0.0" | (33' 0.0", 34' 0.0") -> (33' 0.0", 18' 0.0") |

## Manual QA Bug-Hunt Checklist
- [ ] Do all 8 hip edges solve cleanly with valleys at the two inner courtyard corners?
- [ ] Does brick exterior siding render properly in 3D alongside painted interior drywall?
