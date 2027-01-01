# EstiSketch Built-In Structural PBR Textures

The 512x512 seamless PBR texture sets (`albedo.png`, `normal.png`, `roughness.png`)
in this directory were procedurally generated headlessly with **MaterialCraft 0.5.0**
(`materialcraft-cli`) via `tools/material_pipeline/generate_materials.py`, with
reproducible source graphs stored in `tools/material_pipeline/graphs/`.

- **Normal-map convention**: OpenGL tangent-space (`+Y` up).
- **Format**: 8-bit RGB PNG (`512x512`).
- **Provenance & Licensing**: Generated using MaterialCraft 0.5.0 and its bundled
  SBS procedural library nodes (`pattern_brick_generator`, `pattern_tile_generator`,
  `pattern_polygon_1`, `noise_*`, and `materials/pbr/bricks_001` / `concrete_010`),
  governed by MaterialCraft's bundled library license.
- **Grass PBR set (`grass/`)**: Procedurally synthesized in-house via
  `tools/material_pipeline/generate_grass.py` (deterministic NumPy/Pillow pipeline,
  512x512 8-bit RGB PNG, OpenGL `+Y` tangent-space normal convention), licensed under
  the EstiSketch repository license.
- **Ribbed metal siding PBR set (`metal_siding/`)**: Procedurally synthesized in-house
  via `tools/material_pipeline/generate_metal_siding.py` (deterministic NumPy/Pillow
  pipeline, 512x512 8-bit RGB PNG, OpenGL `+Y` tangent-space normal convention), licensed
  under the EstiSketch repository license.
- **T-111 vertical grooved siding PBR set (`t111_siding/`)**: Procedurally synthesized
  in-house via `tools/material_pipeline/generate_t111_siding.py` (deterministic NumPy/Pillow
  pipeline, 512x512 8-bit RGB PNG, OpenGL `+Y` tangent-space normal convention), licensed
  under the EstiSketch repository license.
