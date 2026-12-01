# Plan 18: Mediterranean Villa with Curved Rotunda Entry (44' x 36')

- **Difficulty Tier:** Complex
- **Reference Archive:** `18_split_wing_curved_gallery_villa.esk`
- **Target Living/Footprint Area:** ~1,700 sq ft
- **Stories / Levels:** 1
- **Roof System:** 5/12 Tile Hip Main Roof + 5/12 Conical Rotunda Roof
- **Object Counts:** 10 walls | 5 rooms | 6 doors | 5 windows | 16 fixtures | 0 stairs | 2 roofs

## Features Exercised
- Curved wall hosting BOTH a 60" double entry door AND flanking casement windows
- Multiple decorative floor patterns (wood_herringbone, tile_diamond, tile_hex)
- 9' walls, Stucco finish, Tile roof & 135 deg North Compass azimuth

## Step-by-Step Manual Drawing Instructions

> **Coordinate & Unit Tip:** All dimensions below are in **feet and inches**. Start a **New Project** (`Ctrl+N`), verify **Snap** is enabled, and use the length-entry dialog (`L` while drawing a wall) or ruler readouts to hit exact spans.

### Phase 1: Stepped L-Shell & Curved Rotunda
1. Draw the 6-wall L-shaped Stucco exterior perimeter (9' 0" tall): top bar 44' 0" x 18' 0", South-West wing 28' 0" x 18' 0".
2. Add the 8' 0" radius curved Rotunda arc wall along the inner South-East wall and place a 60" Double Door at its apex with two Casement windows flanking it.

### Phase 2: Rooms, Patterns, Fixtures & Tile Hip Roof
1. Create Office, Kitchen & Dining, Primary Bath, Primary Bedroom, and Curved Rotunda Foyer with distinct herringbone/diamond/hex patterns.
2. Set North Azimuth to 135 deg, add exterior dimension chain and leader callout, and generate a 5/12 Tile Hip roof over the L-shell.
3. Select the curved Rotunda wall as Eave and generate a matching 5/12 conical Tile roof (12" overhang) over the rotunda.

## Exact Reference Geometry Schedule

### Rooms
| Room # | Name | Level | Type | Floor Pattern | Area (sq ft) |
| :--- | :--- | :--- | :--- | :--- | ---: |
| 101 | Office / Library | Level 1 | office | wood_herringbone | 360.0 |
| 102 | Kitchen & Dining | Level 1 | kitchen | tile_diamond | 432.0 |
| 103 | Primary Bath | Level 1 | bathroom | tile_hex | 252.0 |
| 104 | Primary Bedroom | Level 1 | bedroom | wood_plank | 252.0 |
| 105 | Curved Rotunda Foyer | Level 1 | living | tile_diamond | 99.9 |

### Walls
| # | Level | Kind | Start | End | Thick | Height | Notes |
| ---: | :--- | :--- | :--- | :--- | ---: | ---: | :--- |
| 1 | Level 1 | Exterior | (0' 0.0", 0' 0.0") | (44' 0.0", 0' 0.0") | 6.0" | 9' 0.0" | Footer, Stucco |
| 2 | Level 1 | Exterior | (44' 0.0", 0' 0.0") | (44' 0.0", 18' 0.0") | 6.0" | 9' 0.0" | Footer, Stucco |
| 3 | Level 1 | Exterior | (44' 0.0", 18' 0.0") | (28' 0.0", 18' 0.0") | 6.0" | 9' 0.0" | Footer, Stucco |
| 4 | Level 1 | Exterior | (28' 0.0", 18' 0.0") | (28' 0.0", 36' 0.0") | 6.0" | 9' 0.0" | Footer, Stucco |
| 5 | Level 1 | Exterior | (28' 0.0", 36' 0.0") | (0' 0.0", 36' 0.0") | 6.0" | 9' 0.0" | Footer, Stucco |
| 6 | Level 1 | Exterior | (0' 0.0", 36' 0.0") | (0' 0.0", 0' 0.0") | 6.0" | 9' 0.0" | Footer, Stucco |
| 7 | Level 1 | Exterior | (28' 0.0", 18' 0.0") | (28' 0.0", 34' 0.0") | 6.0" | 9' 0.0" | Curved R=8' 0.0", Footer, Stucco |
| 8 | Level 1 | Interior | (20' 0.0", 0' 0.0") | (20' 0.0", 18' 0.0") | 4.5" | 9' 0.0" | - |
| 9 | Level 1 | Interior | (0' 0.0", 18' 0.0") | (28' 0.0", 18' 0.0") | 4.5" | 9' 0.0" | - |
| 10 | Level 1 | Interior | (14' 0.0", 18' 0.0") | (14' 0.0", 36' 0.0") | 4.5" | 9' 0.0" | - |

### Doors & Windows
| Kind | Subtype | Width | Height | Wall Span |
| :--- | :--- | ---: | ---: | :--- |
| Door | single (left, inswing) | 2' 8.0" | 6' 8.0" | (0' 0.0", 18' 0.0") -> (28' 0.0", 18' 0.0") |
| Door | frame (left, inswing) | 5' 0.0" | 7' 0.0" | (0' 0.0", 18' 0.0") -> (28' 0.0", 18' 0.0") |
| Door | single (left, inswing) | 2' 8.0" | 6' 8.0" | (20' 0.0", 0' 0.0") -> (20' 0.0", 18' 0.0") |
| Door | single (right, inswing) | 2' 6.0" | 6' 8.0" | (14' 0.0", 18' 0.0") -> (14' 0.0", 36' 0.0") |
| Door | frame (left, inswing) | 8' 0.0" | 7' 0.0" | (28' 0.0", 18' 0.0") -> (28' 0.0", 36' 0.0") |
| Door | double (left, inswing) | 5' 0.0" | 7' 0.0" | (28' 0.0", 18' 0.0") -> (28' 0.0", 34' 0.0") |
| Window | casement | 3' 0.0" | 4' 6.0" | (28' 0.0", 18' 0.0") -> (28' 0.0", 34' 0.0") |
| Window | casement | 3' 0.0" | 4' 6.0" | (28' 0.0", 18' 0.0") -> (28' 0.0", 34' 0.0") |
| Window | picture | 6' 0.0" | 4' 6.0" | (0' 0.0", 0' 0.0") -> (44' 0.0", 0' 0.0") |
| Window | casement | 3' 0.0" | 3' 0.0" | (0' 0.0", 0' 0.0") -> (44' 0.0", 0' 0.0") |
| Window | casement | 4' 0.0" | 4' 0.0" | (0' 0.0", 0' 0.0") -> (44' 0.0", 0' 0.0") |

## Manual QA Bug-Hunt Checklist
- [ ] Does the 60" double door on the curved rotunda wall orient and swing cleanly in 2D and 3D?
- [ ] Do wood_herringbone and tile_diamond floor patterns render accurately inside non-rectangular rooms?
