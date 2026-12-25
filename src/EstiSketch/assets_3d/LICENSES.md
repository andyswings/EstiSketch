# EstiSketch 3D Architectural Asset Pack — Provenance & Licensing

All bundled models in `src/EstiSketch/assets_3d/` are released clean-room under **`CC0-1.0`**
(Public Domain) for friction-free commercial and open-source distribution.

- **Recolor Slots:** Material slots listed in `recolor_slots` within `manifest.json` inherit
  custom colors & PBR presets from the Fixture Properties inspector and 3D Paint Brush.
- **Generators:** Sculpted `.glb` meshes live under `<category>/<id>.glb`; parametric
  cabinetry/millwork/rugs use native Rust `parametric_rust` builders.

## Bundled Asset Ledger

| Asset ID | Label | Category | Generator | Tris | Size (m) | License |
| :--- | :--- | :--- | :--- | :---: | :--- | :--- |
| `base_cabinet` | Base Cabinet | `kitchen_cabinet` | `parametric_rust` | 0 | 0.61×0.61×0.88 | CC0-1.0 |
| `base_drawer_cabinet` | Drawer Base Cabinet | `kitchen_cabinet` | `parametric_rust` | 0 | 0.61×0.61×0.88 | CC0-1.0 |
| `sink_base_cabinet` | Sink Base Cabinet | `kitchen_cabinet` | `parametric_rust` | 0 | 0.91×0.61×0.88 | CC0-1.0 |
| `corner_base_cabinet` | Corner Base Cabinet | `kitchen_cabinet` | `parametric_rust` | 0 | 0.91×0.91×0.88 | CC0-1.0 |
| `upper_cabinet` | Upper Wall Cabinet | `kitchen_cabinet` | `parametric_rust` | 0 | 0.61×0.30×0.76 | CC0-1.0 |
| `corner_upper_cabinet` | Corner Upper Cabinet | `kitchen_cabinet` | `parametric_rust` | 0 | 0.61×0.61×0.76 | CC0-1.0 |
| `tall_pantry` | Tall Pantry Cabinet | `kitchen_cabinet` | `parametric_rust` | 0 | 0.61×0.61×2.13 | CC0-1.0 |
| `island_cabinet` | Kitchen Island Base | `kitchen_cabinet` | `parametric_rust` | 0 | 1.83×0.91×0.88 | CC0-1.0 |
| `vanity_single` | Single Bath Vanity | `bathroom_vanity` | `parametric_rust` | 0 | 0.91×0.53×0.81 | CC0-1.0 |
| `vanity_double` | Double Bath Vanity | `bathroom_vanity` | `parametric_rust` | 0 | 1.52×0.53×0.81 | CC0-1.0 |
| `toilet` | Toilet (Water Closet) | `bathroom_fixture` | `glb` | 916 | 0.46×0.71×0.74 | CC0-1.0 |
| `bathtub` | Bathtub (60x30) | `bathroom_fixture` | `glb` | 944 | 1.52×0.76×0.46 | CC0-1.0 |
| `shower_square` | Shower Enclosure (36x36) | `bathroom_fixture` | `parametric_rust` | 0 | 0.91×0.91×2.03 | CC0-1.0 |
| `shower_corner` | Corner Neo-Angle Shower | `bathroom_fixture` | `parametric_rust` | 0 | 0.97×0.97×2.03 | CC0-1.0 |
| `custom_tile_shower` | Custom Tile Shower | `bathroom_fixture` | `parametric_rust` | 0 | 1.52×0.91×2.13 | CC0-1.0 |
| `pedestal_sink` | Pedestal / Lavatory Sink | `bathroom_fixture` | `glb` | 1676 | 0.56×0.48×0.86 | CC0-1.0 |
| `kitchen_sink_single` | Kitchen Sink (Single Bowl) | `bathroom_fixture` | `glb` | 1412 | 0.64×0.56×0.44 | CC0-1.0 |
| `kitchen_sink_double` | Kitchen Sink (Double Bowl) | `bathroom_fixture` | `glb` | 1864 | 0.84×0.56×0.44 | CC0-1.0 |
| `utility_sink` | Laundry / Utility Sink | `bathroom_fixture` | `glb` | 2140 | 0.61×0.56×0.86 | CC0-1.0 |
| `refrigerator` | Refrigerator | `kitchen_appliance` | `glb` | 824 | 0.91×0.76×1.78 | CC0-1.0 |
| `range_stove` | Range / Stove (30") | `kitchen_appliance` | `glb` | 1172 | 0.76×0.66×0.91 | CC0-1.0 |
| `cooktop` | Drop-In Cooktop | `kitchen_appliance` | `glb` | 632 | 0.76×0.53×0.10 | CC0-1.0 |
| `wall_oven` | Built-In Wall Oven | `kitchen_appliance` | `glb` | 600 | 0.76×0.61×0.72 | CC0-1.0 |
| `dishwasher` | Dishwasher (24") | `kitchen_appliance` | `glb` | 600 | 0.61×0.61×0.86 | CC0-1.0 |
| `range_hood` | Range Hood | `kitchen_appliance` | `glb` | 376 | 0.76×0.46×0.20 | CC0-1.0 |
| `microwave` | Over-Range Microwave | `kitchen_appliance` | `glb` | 600 | 0.76×0.38×0.36 | CC0-1.0 |
| `washer` | Clothes Washer | `laundry_appliance` | `glb` | 664 | 0.69×0.76×0.97 | CC0-1.0 |
| `dryer` | Clothes Dryer | `laundry_appliance` | `glb` | 664 | 0.69×0.76×0.97 | CC0-1.0 |
| `water_heater` | Water Heater | `mechanical_utility` | `parametric_rust` | 0 | 0.56×0.56×1.52 | CC0-1.0 |
| `furnace` | Furnace / Air Handler | `mechanical_utility` | `parametric_rust` | 0 | 0.61×0.71×1.22 | CC0-1.0 |
| `air_conditioner` | A/C Condenser Unit | `mechanical_utility` | `parametric_rust` | 0 | 0.76×0.76×0.86 | CC0-1.0 |
| `hvac_supply_floor` | Floor Supply Register (4×10) | `mechanical_utility` | `parametric_rust` | 0 | 0.25×0.10×0.03 | CC0-1.0 |
| `hvac_supply_ceiling` | Ceiling Supply Diffuser (12×12) | `mechanical_utility` | `parametric_rust` | 0 | 0.30×0.30×0.05 | CC0-1.0 |
| `hvac_supply_wall` | Wall Supply Register | `mechanical_utility` | `parametric_rust` | 0 | 0.30×0.10×0.15 | CC0-1.0 |
| `hvac_return_wall` | Wall Return Air Grille (20×14) | `mechanical_utility` | `parametric_rust` | 0 | 0.51×0.10×0.36 | CC0-1.0 |
| `hvac_return_ceiling` | Ceiling Return Air Grille (20×20) | `mechanical_utility` | `parametric_rust` | 0 | 0.51×0.51×0.05 | CC0-1.0 |
| `thermostat_wall` | Wall Thermostat | `mechanical_utility` | `parametric_rust` | 0 | 0.15×0.15×0.11 | CC0-1.0 |
| `mini_split_indoor` | Mini-Split Indoor Wall Unit | `mechanical_utility` | `parametric_rust` | 0 | 0.86×0.23×0.30 | CC0-1.0 |
| `recessed_light` | Recessed Ceiling Light | `lighting_ventilation` | `parametric_rust` | 0 | 0.15×0.15×0.05 | CC0-1.0 |
| `recessed_light_wet` | Wet-Rated Shower Light | `lighting_ventilation` | `parametric_rust` | 0 | 0.15×0.15×0.05 | CC0-1.0 |
| `ceiling_light` | Flush-Mount Ceiling Light | `lighting_ventilation` | `parametric_rust` | 0 | 0.36×0.36×0.11 | CC0-1.0 |
| `wall_sconce` | Vanity Wall Sconce | `lighting_ventilation` | `parametric_rust` | 0 | 0.25×0.15×0.20 | CC0-1.0 |
| `exhaust_fan` | Ceiling Exhaust Fan | `lighting_ventilation` | `parametric_rust` | 0 | 0.25×0.25×0.06 | CC0-1.0 |
| `ceiling_fan` | Ceiling Fan w/ Light | `lighting_ventilation` | `parametric_rust` | 0 | 1.32×1.32×0.36 | CC0-1.0 |
| `pendant_light` | Pendant Light | `lighting_ventilation` | `glb` | 208 | 0.40×0.40×0.74 | CC0-1.0 |
| `chandelier` | Chandelier | `lighting_ventilation` | `parametric_rust` | 0 | 0.71×0.71×0.61 | CC0-1.0 |
| `exterior_wall_light` | Exterior Wall Lantern / Coach Light | `lighting_ventilation` | `parametric_rust` | 0 | 0.20×0.20×0.36 | CC0-1.0 |
| `smoke_detector` | Smoke / CO Detector | `lighting_ventilation` | `parametric_rust` | 0 | 0.15×0.15×0.05 | CC0-1.0 |
| `outlet_duplex` | Duplex Outlet (120V) | `electrical` | `parametric_rust` | 0 | 0.15×0.15×0.11 | CC0-1.0 |
| `outlet_gfci` | GFCI Outlet (Wet/Kitchen/Bath) | `electrical` | `parametric_rust` | 0 | 0.15×0.15×0.11 | CC0-1.0 |
| `outlet_quad` | Quad / 4-Plex Outlet | `electrical` | `parametric_rust` | 0 | 0.20×0.15×0.11 | CC0-1.0 |
| `outlet_240v` | 240V Appliance Outlet (Range/Dryer) | `electrical` | `parametric_rust` | 0 | 0.18×0.15×0.11 | CC0-1.0 |
| `outlet_weatherproof` | Weatherproof Exterior Outlet (WP) | `electrical` | `parametric_rust` | 0 | 0.15×0.15×0.13 | CC0-1.0 |
| `outlet_floor` | Floor Outlet | `electrical` | `parametric_rust` | 0 | 0.15×0.15×0.03 | CC0-1.0 |
| `switch_single` | Single-Pole Switch ($) | `electrical` | `parametric_rust` | 0 | 0.15×0.15×0.11 | CC0-1.0 |
| `switch_3way` | 3-Way Switch ($3) | `electrical` | `parametric_rust` | 0 | 0.15×0.15×0.11 | CC0-1.0 |
| `switch_dimmer` | Dimmer Switch ($D) | `electrical` | `parametric_rust` | 0 | 0.15×0.15×0.11 | CC0-1.0 |
| `electrical_panel` | Main Electrical Panel (200A) | `electrical` | `parametric_rust` | 0 | 0.41×0.11×0.76 | CC0-1.0 |
| `electrical_subpanel` | Electrical Subpanel (100A) | `electrical` | `parametric_rust` | 0 | 0.30×0.10×0.51 | CC0-1.0 |
| `sofa` | Sofa (3-Seat) | `living_furniture` | `glb` | 4200 | 2.13×0.91×0.86 | CC0-1.0 |
| `loveseat` | Loveseat (2-Seat) | `living_furniture` | `glb` | 4000 | 1.52×0.91×0.86 | CC0-1.0 |
| `armchair` | Armchair | `living_furniture` | `glb` | 2464 | 0.86×0.86×0.86 | CC0-1.0 |
| `coffee_table` | Coffee Table | `living_furniture` | `glb` | 552 | 1.22×0.61×0.46 | CC0-1.0 |
| `end_table` | End Table | `living_furniture` | `glb` | 364 | 0.56×0.56×0.61 | CC0-1.0 |
| `tv_console` | TV / Media Console | `living_furniture` | `glb` | 928 | 1.52×0.46×0.61 | CC0-1.0 |
| `bed_king` | King Bed | `bedroom_furniture` | `glb` | 4200 | 1.93×2.03×1.08 | CC0-1.0 |
| `bed_queen` | Queen Bed | `bedroom_furniture` | `glb` | 4200 | 1.52×2.03×1.06 | CC0-1.0 |
| `bed_twin` | Twin Bed | `bedroom_furniture` | `glb` | 3624 | 0.99×1.91×0.96 | CC0-1.0 |
| `nightstand` | Nightstand | `bedroom_furniture` | `glb` | 1000 | 0.56×0.46×0.61 | CC0-1.0 |
| `dresser` | Dresser | `bedroom_furniture` | `glb` | 1896 | 1.52×0.48×0.86 | CC0-1.0 |
| `dining_table` | Dining Table (6-Seat) | `dining_furniture` | `glb` | 552 | 1.83×0.91×0.76 | CC0-1.0 |
| `dining_chair` | Dining Chair | `dining_furniture` | `glb` | 2344 | 0.48×0.51×0.89 | CC0-1.0 |
| `desk` | Office Desk | `office_furniture` | `glb` | 572 | 1.52×0.76×0.76 | CC0-1.0 |
| `office_chair` | Office Chair | `office_furniture` | `glb` | 3996 | 0.61×0.61×0.97 | CC0-1.0 |
| `bookshelf` | Bookshelf | `office_furniture` | `glb` | 2444 | 0.91×0.36×1.83 | CC0-1.0 |
| `floating_vanity` | Floating Wall Vanity | `bathroom_vanity` | `parametric_rust` | 0 | 0.91×0.53×0.56 | CC0-1.0 |
| `linen_tower` | Bathroom Linen Tower | `bathroom_vanity` | `parametric_rust` | 0 | 0.46×0.46×1.83 | CC0-1.0 |
| `upper_glass_cabinet` | Upper Glass-Front Cabinet | `kitchen_cabinet` | `parametric_rust` | 0 | 0.76×0.30×0.91 | CC0-1.0 |
| `island_waterfall` | Waterfall Kitchen Island | `kitchen_cabinet` | `parametric_rust` | 0 | 2.13×1.02×0.91 | CC0-1.0 |
| `dining_table_oval` | Oval Dining Table | `dining_furniture` | `parametric_rust` | 0 | 1.98×1.07×0.76 | CC0-1.0 |
| `conference_table` | Conference Table (10-Seat) | `office_furniture` | `parametric_rust` | 0 | 3.05×1.22×0.76 | CC0-1.0 |
| `desk_l_shaped` | L-Shaped Executive Desk | `office_furniture` | `parametric_rust` | 0 | 1.68×1.52×0.76 | CC0-1.0 |
| `console_table` | Entry Console Table | `living_furniture` | `parametric_rust` | 0 | 1.37×0.38×0.79 | CC0-1.0 |
| `media_credenza` | Low Media Credenza | `living_furniture` | `parametric_rust` | 0 | 1.83×0.46×0.61 | CC0-1.0 |
| `wall_tv_flat` | Wall-Mounted Flat TV (65") | `decor_plants` | `parametric_rust` | 0 | 1.47×0.09×0.84 | CC0-1.0 |
| `fireplace_mantel` | Fireplace with Hearth & Mantel | `decor_plants` | `parametric_rust` | 0 | 1.52×0.56×1.37 | CC0-1.0 |
| `area_rug_rect` | Area Rug (8'x10') | `decor_plants` | `parametric_rust` | 0 | 3.05×2.44×0.02 | CC0-1.0 |
| `area_rug_round` | Round Area Rug (6' Dia) | `decor_plants` | `parametric_rust` | 0 | 1.83×1.83×0.02 | CC0-1.0 |
| `closet_rod_shelf` | Closet Shelf & Hanging Rod | `bedroom_furniture` | `parametric_rust` | 0 | 1.22×0.36×0.15 | CC0-1.0 |
| `garage_storage_rack` | Garage Heavy Storage Rack | `outdoor_site` | `parametric_rust` | 0 | 1.22×0.61×1.83 | CC0-1.0 |
| `workbench` | Garage Workbench (60") | `outdoor_site` | `parametric_rust` | 0 | 1.52×0.71×0.91 | CC0-1.0 |
| `pool_table` | Billiard / Pool Table (8') | `living_furniture` | `parametric_rust` | 0 | 2.54×1.42×0.79 | CC0-1.0 |
| `filing_cabinet` | 3-Drawer Filing Cabinet | `office_furniture` | `parametric_rust` | 0 | 0.46×0.61×1.02 | CC0-1.0 |
| `toilet_wall_hung` | Wall-Hung Modern Toilet | `bathroom_fixture` | `glb` | 524 | 0.38×0.56×0.46 | CC0-1.0 |
| `bidet` | Porcelain Bidet | `bathroom_fixture` | `glb` | 312 | 0.38×0.56×0.48 | CC0-1.0 |
| `urinal` | Wall-Mounted Urinal | `bathroom_fixture` | `glb` | 420 | 0.38×0.34×0.82 | CC0-1.0 |
| `bathtub_freestanding` | Freestanding Soaking Tub | `bathroom_fixture` | `glb` | 908 | 1.68×0.84×0.76 | CC0-1.0 |
| `bathtub_corner_soaking` | Corner Soaking Tub (60x60) | `bathroom_fixture` | `glb` | 1596 | 1.52×1.52×0.58 | CC0-1.0 |
| `vessel_sink` | Countertop Vessel Sink | `bathroom_fixture` | `glb` | 1520 | 0.50×0.45×0.24 | CC0-1.0 |
| `farmhouse_apron_sink` | Farmhouse Apron Kitchen Sink | `bathroom_fixture` | `glb` | 1624 | 0.84×0.56×0.44 | CC0-1.0 |
| `towel_warmer` | Heated Wall Towel Warmer | `bathroom_fixture` | `glb` | 2428 | 0.54×0.11×1.05 | CC0-1.0 |
| `refrigerator_french_door` | French Door Refrigerator | `kitchen_appliance` | `glb` | 1048 | 0.91×0.81×1.78 | CC0-1.0 |
| `refrigerator_wine_cooler` | Under-Counter Wine Cooler | `kitchen_appliance` | `glb` | 1540 | 0.61×0.61×0.88 | CC0-1.0 |
| `range_48_pro` | 48" Pro Dual-Fuel Range | `kitchen_appliance` | `glb` | 1588 | 1.22×0.73×1.07 | CC0-1.0 |
| `double_wall_oven` | Double Wall Oven (30") | `kitchen_appliance` | `glb` | 824 | 0.76×0.61×1.28 | CC0-1.0 |
| `range_hood_chimney` | Chimney Wall Range Hood | `kitchen_appliance` | `glb` | 564 | 0.91×0.53×0.84 | CC0-1.0 |
| `range_hood_island` | Ceiling Island Range Hood | `kitchen_appliance` | `glb` | 564 | 1.07×0.66×0.84 | CC0-1.0 |
| `washer_dryer_stacked` | Stacked Washer / Dryer Tower | `laundry_appliance` | `glb` | 1012 | 0.69×0.76×1.91 | CC0-1.0 |
| `chest_freezer` | Garage Chest Freezer | `laundry_appliance` | `glb` | 412 | 1.07×0.69×0.86 | CC0-1.0 |
| `sectional_sofa_l` | L-Shaped Sectional Sofa | `living_furniture` | `glb` | 4200 | 2.64×2.13×0.86 | CC0-1.0 |
| `sectional_sofa_u` | U-Shaped Pit Sectional | `living_furniture` | `glb` | 4200 | 3.10×2.13×0.86 | CC0-1.0 |
| `sofa_sleeper` | Queen Sleeper Sofa | `living_furniture` | `glb` | 4200 | 2.13×0.97×0.86 | CC0-1.0 |
| `chaise_lounge` | Chaise Lounge | `living_furniture` | `glb` | 2088 | 0.84×1.68×0.84 | CC0-1.0 |
| `ottoman` | Upholstered Ottoman | `living_furniture` | `glb` | 944 | 0.76×0.61×0.43 | CC0-1.0 |
| `accent_stool` | Round Upholstered Pouf | `living_furniture` | `glb` | 240 | 0.46×0.46×0.46 | CC0-1.0 |
| `bar_stool` | Bar Stool (30" Seat) | `dining_furniture` | `glb` | 1792 | 0.42×0.42×0.94 | CC0-1.0 |
| `counter_stool` | Counter Stool (25" Seat) | `dining_furniture` | `glb` | 1792 | 0.42×0.42×0.82 | CC0-1.0 |
| `dining_bench` | Upholstered Dining Bench | `dining_furniture` | `glb` | 1132 | 1.37×0.41×0.46 | CC0-1.0 |
| `dining_table_round` | Round Pedestal Dining Table (48") | `dining_furniture` | `glb` | 432 | 1.22×1.22×0.76 | CC0-1.0 |
| `gaming_chair` | High-Back Ergonomic Chair | `office_furniture` | `glb` | 3996 | 0.66×0.66×1.24 | CC0-1.0 |
| `bed_full` | Full / Double Bed | `bedroom_furniture` | `glb` | 4200 | 1.37×1.91×1.02 | CC0-1.0 |
| `bed_california_king` | California King Bed | `bedroom_furniture` | `glb` | 4200 | 1.83×2.13×1.08 | CC0-1.0 |
| `bed_bunk` | Twin-Over-Twin Bunk Bed | `bedroom_furniture` | `glb` | 4200 | 1.04×2.01×1.68 | CC0-1.0 |
| `baby_crib` | Nursery Baby Crib | `bedroom_furniture` | `glb` | 2908 | 1.37×0.76×0.97 | CC0-1.0 |
| `wardrobe_armoire` | Wardrobe Armoire Closet | `bedroom_furniture` | `glb` | 1000 | 1.07×0.56×1.98 | CC0-1.0 |
| `vanity_makeup_table` | Dressing Vanity Table & Mirror | `bedroom_furniture` | `glb` | 1236 | 1.12×0.48×1.32 | CC0-1.0 |
| `table_lamp` | Ceramic Table Lamp | `lighting_ventilation` | `glb` | 274 | 0.36×0.36×0.56 | CC0-1.0 |
| `floor_lamp` | Standing Floor Lamp | `lighting_ventilation` | `glb` | 252 | 0.44×0.44×1.58 | CC0-1.0 |
| `chandelier_linear` | Linear Dining Chandelier | `lighting_ventilation` | `glb` | 1072 | 1.22×0.24×0.74 | CC0-1.0 |
| `chandelier_round` | 6-Arm Brass Chandelier | `lighting_ventilation` | `glb` | 3176 | 0.76×0.76×0.75 | CC0-1.0 |
| `ceiling_flush_light` | Ceiling Drum Flush Mount | `lighting_ventilation` | `glb` | 412 | 0.38×0.38×0.12 | CC0-1.0 |
| `potted_plant_small` | Small Tabletop Potted Plant | `decor_plants` | `glb` | 840 | 0.36×0.36×0.44 | CC0-1.0 |
| `potted_plant_tall` | Tall Fiddle-Leaf Tree in Pot | `decor_plants` | `glb` | 1236 | 0.72×0.72×1.65 | CC0-1.0 |
| `monstera_planter` | Monstera Planter | `decor_plants` | `glb` | 3268 | 0.76×0.76×1.05 | CC0-1.0 |
| `piano_upright` | Upright Acoustic Piano | `decor_plants` | `glb` | 2632 | 1.48×0.61×1.18 | CC0-1.0 |
| `wall_mirror_round` | Round Brass Wall Mirror (35") | `decor_plants` | `glb` | 320 | 0.88×0.05×0.88 | CC0-1.0 |
| `wall_art_framed` | Framed Wall Art (44"x34") | `decor_plants` | `glb` | 564 | 1.12×0.05×0.86 | CC0-1.0 |
| `coat_rack` | Standing Entry Coat Rack | `decor_plants` | `glb` | 320 | 0.44×0.44×1.74 | CC0-1.0 |
| `bench_entryway` | Mudroom Entry Bench | `decor_plants` | `glb` | 1132 | 1.22×0.42×0.46 | CC0-1.0 |
| `patio_lounge_chair` | Patio Poolside Lounger | `outdoor_site` | `glb` | 1320 | 0.76×1.92×0.84 | CC0-1.0 |
| `patio_table_umbrella` | Patio Dining Table & Umbrella | `outdoor_site` | `glb` | 376 | 2.64×2.64×2.40 | CC0-1.0 |
| `bbq_grill` | Outdoor BBQ Grill Station | `outdoor_site` | `glb` | 788 | 1.37×0.61×1.17 | CC0-1.0 |
| `fire_pit` | Stone Outdoor Fire Pit | `outdoor_site` | `glb` | 336 | 1.07×1.07×0.40 | CC0-1.0 |
| `hot_tub` | Outdoor Spa / Hot Tub (7'x7') | `outdoor_site` | `glb` | 712 | 2.13×2.13×0.91 | CC0-1.0 |
| `car_sedan` | Midsize Sedan (Garage Bay Check) | `outdoor_site` | `glb` | 1484 | 1.84×4.62×1.44 | CC0-1.0 |
| `car_suv` | Full-Size SUV (Garage Bay Check) | `outdoor_site` | `glb` | 1484 | 1.96×4.82×1.74 | CC0-1.0 |
| `tree_deciduous` | Deciduous Shade Tree | `outdoor_site` | `glb` | 1324 | 3.05×3.05×4.57 | CC0-1.0 |
| `shrub_round` | Landscape Boxwood Shrub | `outdoor_site` | `glb` | 784 | 1.07×1.07×0.91 | CC0-1.0 |
