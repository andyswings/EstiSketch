//! GLSL 330 Core shader sources for directional shadows, sky/ground, and stylized PBR surfaces.

pub const SHADOW_VERT: &str = r#"#version 330 core
layout (location = 0) in vec3 a_pos;
uniform mat4 u_light_vp;
uniform mat4 u_model;

out vec3 v_world_pos;

void main() {
    vec4 world_pos = u_model * vec4(a_pos, 1.0);
    v_world_pos = world_pos.xyz;
    gl_Position = u_light_vp * world_pos;
}
"#;

pub const SHADOW_FRAG: &str = r#"#version 330 core
in vec3 v_world_pos;
uniform int u_section_enabled;
uniform vec4 u_section_plane;

void main() {
    if (u_section_enabled != 0 && dot(u_section_plane.xyz, v_world_pos) - u_section_plane.w > 0.0) {
        discard;
    }
}
"#;

pub const SKY_VERT: &str = r#"#version 330 core
out vec2 v_ndc;

void main() {
    const vec2 POS[3] = vec2[3](
        vec2(-1.0, -1.0),
        vec2( 3.0, -1.0),
        vec2(-1.0,  3.0)
    );
    v_ndc = POS[gl_VertexID];
    gl_Position = vec4(v_ndc, 0.9999, 1.0);
}
"#;

pub const SKY_FRAG: &str = r#"#version 330 core
in vec2 v_ndc;
layout (location = 0) out vec4 frag_color;
layout (location = 1) out vec4 frag_normal;

uniform mat4 u_inv_vp;
uniform vec3 u_cam_pos;
uniform vec3 u_sun_dir;
uniform int u_render_style;
uniform float u_dusk_factor;

void sky_palette(vec3 sun_dir, int style, out vec3 zenith, out vec3 horizon, out vec3 sun_col) {
    if (style == 2) {
        zenith = vec3(0.11, 0.22, 0.38);
        horizon = vec3(0.16, 0.31, 0.50);
        sun_col = vec3(0.55, 0.72, 0.95);
        return;
    }
    float sz = sun_dir.z;
    float golden = smoothstep(0.36, 0.06, sz) * smoothstep(-0.14, 0.02, sz);
    float night = smoothstep(0.06, -0.14, sz);
    vec3 z_day = vec3(0.38, 0.61, 0.88);
    vec3 h_day = vec3(0.86, 0.89, 0.93);
    vec3 z_gold = vec3(0.24, 0.36, 0.62);
    vec3 h_gold = vec3(0.98, 0.62, 0.38);
    vec3 z_night = vec3(0.03, 0.05, 0.12);
    vec3 h_night = vec3(0.09, 0.13, 0.24);
    zenith = mix(mix(z_day, z_gold, golden), z_night, night);
    horizon = mix(mix(h_day, h_gold, golden), h_night, night);
    sun_col = mix(mix(vec3(1.0, 0.95, 0.84), vec3(1.0, 0.56, 0.28), golden), vec3(0.28, 0.36, 0.55), night);
}

void main() {
    vec4 near_w = u_inv_vp * vec4(v_ndc, -1.0, 1.0);
    vec4 far_w  = u_inv_vp * vec4(v_ndc,  1.0, 1.0);
    vec3 ray = normalize(far_w.xyz / far_w.w - near_w.xyz / near_w.w);
    vec3 sun_n = normalize(u_sun_dir);
    frag_normal = vec4(0.5, 0.5, 0.5, 0.0);

    vec3 zenith;
    vec3 horizon;
    vec3 sun_col;
    sky_palette(sun_n, u_render_style, zenith, horizon, sun_col);

    if (ray.z >= -0.002) {
        float h = clamp(ray.z, 0.0, 1.0);
        vec3 col = mix(horizon, zenith, pow(h, 0.52));
        float sun_dot = max(dot(ray, sun_n), 0.0);
        float glow = (1.0 - smoothstep(0.08, 0.45, sun_n.z)) * pow(sun_dot, 8.0) * 0.28 * (1.0 - u_dusk_factor * 0.5);
        float disc = pow(sun_dot, 96.0) * mix(0.65, 0.08, smoothstep(0.02, -0.08, sun_n.z));
        col += sun_col * (disc + glow);
        frag_color = vec4(col, 1.0);
    } else {
        float t = -u_cam_pos.z / min(ray.z, -0.002);
        vec2 hit = u_cam_pos.xy + ray.xy * min(t, 250.0);
        vec3 day_g = (u_render_style == 1) ? vec3(0.88, 0.87, 0.84) : vec3(0.76, 0.78, 0.72);
        vec3 base_g = (u_render_style == 2)
            ? vec3(0.14, 0.26, 0.43)
            : mix(day_g, day_g * vec3(0.24, 0.28, 0.38), u_dusk_factor * 0.85);
        vec2 grid = abs(fract(hit - 0.5) - 0.5) / max(fwidth(hit), vec2(0.001));
        float line = 1.0 - min(min(grid.x, grid.y), 1.0);
        float fade = exp(-length(hit - u_cam_pos.xy) * 0.025);
        vec3 col = mix(base_g, base_g * 0.84, line * 0.35 * fade);
        col = mix(horizon, col, fade);
        frag_color = vec4(col, 1.0);
    }
}
"#;

pub const SCENE_VERT: &str = r#"#version 330 core
layout (location = 0) in vec3 a_pos;
layout (location = 1) in vec3 a_normal;
layout (location = 2) in vec2 a_uv;

uniform mat4 u_vp;
uniform mat4 u_light_vp;
uniform mat4 u_model;

out vec3 v_world_pos;
out vec3 v_world_normal;
out vec2 v_uv;
out vec4 v_light_pos;

void main() {
    vec4 world_pos = u_model * vec4(a_pos, 1.0);
    v_world_pos = world_pos.xyz;
    v_world_normal = normalize(mat3(u_model) * a_normal);
    v_uv = a_uv;
    v_light_pos = u_light_vp * world_pos;
    gl_Position = u_vp * world_pos;
}
"#;

pub const SCENE_FRAG: &str = r#"#version 330 core
in vec3 v_world_pos;
in vec3 v_world_normal;
in vec2 v_uv;
in vec4 v_light_pos;

layout (location = 0) out vec4 frag_color;
layout (location = 1) out vec4 frag_normal;

uniform sampler2D u_shadow_map;
uniform sampler2D u_albedo_tex;
uniform int u_has_albedo_tex;
uniform sampler2D u_normal_tex;
uniform int u_has_normal_tex;
uniform sampler2D u_roughness_tex;
uniform int u_has_roughness_tex;
uniform int u_tint_albedo_tex;
uniform vec3 u_cam_pos;
uniform vec3 u_sun_dir;
uniform vec4 u_base_color;
uniform float u_roughness;
uniform float u_metallic;
uniform int u_mat_style;
uniform float u_pattern_scale;
uniform float u_pattern_rot_deg;
uniform int u_render_style;
uniform float u_alpha_override;
uniform int u_highlight_mode;
uniform vec3 u_emission;
uniform int u_section_enabled;
uniform vec4 u_section_plane;
uniform int u_quality_tier;
uniform float u_dusk_factor;

const int MAX_POINT_LIGHTS = 32;
uniform int u_num_point_lights;
uniform vec4 u_point_light_pos[MAX_POINT_LIGHTS];
uniform vec4 u_point_light_col[MAX_POINT_LIGHTS];

const float PI = 3.14159265359;

float hash21(vec2 p) {
    p = fract(p * vec2(123.34, 456.21));
    p += dot(p, p + 45.32);
    return fract(p.x * p.y);
}

float value_noise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    vec2 u = f * f * (3.0 - 2.0 * f);
    float a = hash21(i);
    float b = hash21(i + vec2(1.0, 0.0));
    float c = hash21(i + vec2(0.0, 1.0));
    float d = hash21(i + vec2(1.0, 1.0));
    return mix(mix(a, b, u.x), mix(c, d, u.x), u.y);
}

float fbm2(vec2 p) {
    float v = 0.0;
    float a = 0.5;
    for (int i = 0; i < 4; ++i) {
        v += a * value_noise(p);
        p = p * 2.03 + vec2(17.1, 31.7);
        a *= 0.5;
    }
    return v;
}

vec2 rotate2d(vec2 p, float deg) {
    float r = radians(deg);
    float c = cos(r);
    float s = sin(r);
    return vec2(c * p.x - s * p.y, s * p.x + c * p.y);
}

vec3 perturb_normal_cotangent(vec3 n, vec3 world_pos, vec2 uv, vec3 map_n) {
    vec3 dp1 = dFdx(world_pos);
    vec3 dp2 = dFdy(world_pos);
    vec2 duv1 = dFdx(uv);
    vec2 duv2 = dFdy(uv);
    vec3 dp2perp = cross(dp2, n);
    vec3 dp1perp = cross(n, dp1);
    vec3 t = dp2perp * duv1.x + dp1perp * duv2.x;
    vec3 b = dp2perp * duv1.y + dp1perp * duv2.y;
    float max_len2 = max(dot(t, t), dot(b, b));
    if (max_len2 < 1e-12) {
        return n;
    }
    float invmax = inversesqrt(max_len2);
    return normalize(mat3(t * invmax, b * invmax, n) * map_n);
}

vec3 procedural_albedo(vec3 base, vec2 uv, vec3 n, out float rough_mod) {
    rough_mod = 0.0;
    if (u_render_style == 1) {
        return vec3(0.93, 0.91, 0.87);
    }
    if (u_render_style == 2) {
        return vec3(0.95, 0.97, 0.99);
    }
    vec2 p = rotate2d(uv, u_pattern_rot_deg) / max(u_pattern_scale, 0.1);
    if (u_has_albedo_tex != 0) {
        vec3 tex_rgb = texture(u_albedo_tex, p).rgb;
        return (u_tint_albedo_tex != 0) ? (tex_rgb * base) : tex_rgb;
    }
    if (u_mat_style == 1) {
        // Wood planks & warm grain
        float plank_w = 0.15;
        float row = floor(p.y / plank_w);
        float px = fract((p.x + row * 0.37) * 0.85);
        float py = fract(p.y / plank_w);
        float seam = smoothstep(0.0, 0.03, py) * smoothstep(1.0, 0.97, py) * smoothstep(0.0, 0.015, px);
        float tint = 0.92 + 0.14 * hash21(vec2(floor((p.x + row * 0.37) * 0.85), row));
        float grain = 0.94 + 0.08 * sin(p.x * 28.0 + fbm2(vec2(p.x * 4.0, p.y * 18.0)) * 4.2);
        rough_mod = (1.0 - seam) * 0.12 - (grain - 0.98) * 0.15;
        return base * tint * grain * mix(0.68, 1.0, seam);
    } else if (u_mat_style == 2) {
        // Architectural tile grid with clean grout lines
        vec2 g = fract(p / 0.35);
        float gx = smoothstep(0.0, 0.04, g.x) * smoothstep(1.0, 0.96, g.x);
        float gy = smoothstep(0.0, 0.04, g.y) * smoothstep(1.0, 0.96, g.y);
        float tile_var = 0.95 + 0.08 * hash21(floor(p / 0.35));
        rough_mod = (1.0 - gx * gy) * 0.35;
        return mix(vec3(0.76, 0.75, 0.72), base * tile_var, gx * gy);
    } else if (u_mat_style == 3) {
        // Running-bond brick
        float bh = 0.075;
        float bw = 0.22;
        float row = floor(p.y / bh);
        float xoff = mod(row, 2.0) * (bw * 0.5);
        vec2 b = vec2(fract((p.x + xoff) / bw), fract(p.y / bh));
        float mortar = smoothstep(0.0, 0.08, b.x) * smoothstep(0.0, 0.12, b.y);
        float shade = 0.86 + 0.24 * hash21(vec2(floor((p.x + xoff) / bw), row));
        return mix(vec3(0.78, 0.76, 0.72), base * shade, mortar);
    } else if (u_mat_style == 4) {
        // Lap siding horizontal courses
        float course = fract(v_world_pos.z / 0.16);
        float shadow = mix(0.76, 1.04, smoothstep(0.0, 0.15, course));
        return base * shadow;
    } else if (u_mat_style == 5) {
        // Natural stone masonry blocks & subtle mortar variation
        vec2 block = vec2(floor(p.x * 2.2), floor((p.y + v_world_pos.z * 0.6) * 3.8));
        float var = 0.86 + 0.24 * hash21(block + abs(n.xy) * 2.0);
        float fine = 0.92 + 0.14 * fbm2(p * 10.0);
        return base * var * fine;
    } else if (u_mat_style == 6) {
        // Roof shingles with staggered tab courses aligned to slope-space V
        float course_idx = floor(p.y * 3.5);
        float course = fract(p.y * 3.5);
        float tab = fract(p.x * 1.4 + mod(course_idx, 2.0) * 0.5);
        float tab_seam = smoothstep(0.0, 0.03, tab) * smoothstep(1.0, 0.97, tab);
        float nval = 0.90 + 0.14 * hash21(vec2(floor(p.x * 1.4), course_idx));
        return base * nval * mix(0.84, 1.0, smoothstep(0.0, 0.12, course)) * mix(0.88, 1.0, tab_seam);
    } else if (u_mat_style == 8) {
        // Troweled architectural concrete slab with aggregate stipple and expansion joints
        float stipple = 0.95 + 0.08 * hash21(floor(p * 22.0)) + 0.04 * hash21(floor(p * 68.0));
        float mottle = 0.94 + 0.10 * fbm2(p * 2.8);
        vec2 slab_uv = fract(p / 2.4);
        float joint = 1.0;
        if (abs(n.z) > 0.7) {
            float jx = smoothstep(0.0, 0.008, slab_uv.x) * smoothstep(1.0, 0.992, slab_uv.x);
            float jy = smoothstep(0.0, 0.008, slab_uv.y) * smoothstep(1.0, 0.992, slab_uv.y);
            joint = mix(0.76, 1.0, jx * jy);
        }
        return base * stipple * mottle * joint;
    } else if (u_mat_style == 9) {
        // Interlocking 4:1 herringbone wood planks (4" x 16")
        float w = 0.1016;
        vec2 hp = rotate2d(p, -45.0) / w;
        vec2 ci = floor(hp);
        vec2 cf = fract(hp);
        float phase = mod(ci.x - ci.y, 8.0);
        vec2 pid;
        float u_loc;
        float v_loc;
        float grain_coord;
        if (phase < 4.0) {
            pid = vec2(ci.x - phase, ci.y);
            u_loc = (phase + cf.x) * 0.25;
            v_loc = cf.y;
            grain_coord = hp.y;
        } else {
            pid = vec2(ci.x, ci.y - (7.0 - phase));
            u_loc = ((7.0 - phase) + cf.y) * 0.25;
            v_loc = cf.x;
            grain_coord = hp.x;
        }
        float seam = smoothstep(0.0, 0.015, u_loc) * smoothstep(1.0, 0.985, u_loc)
                   * smoothstep(0.0, 0.055, v_loc) * smoothstep(1.0, 0.945, v_loc);
        float tint = 0.90 + 0.18 * hash21(pid + vec2(phase < 4.0 ? 0.0 : 17.0, 3.0));
        float grain = 0.95 + 0.05 * sin((u_loc * 16.0) + sin(grain_coord * 14.0) * 1.4);
        return base * tint * grain * mix(0.66, 1.0, seam);
    } else if (u_mat_style == 10) {
        // Chevron wood columns (12" columns, 4" courses at +/-45 deg)
        float col_w = 0.3048;
        float dy = 0.1016;
        float col = floor(p.x / col_w);
        float lx = fract(p.x / col_w) * col_w;
        float even = mod(col, 2.0);
        float y_shear = (even < 0.5) ? (p.y - lx) : (p.y - (col_w - lx));
        float row = floor(y_shear / dy);
        float ly = fract(y_shear / dy);
        float col_seam = smoothstep(0.0, 0.018, lx / col_w) * smoothstep(1.0, 0.982, lx / col_w);
        float row_seam = smoothstep(0.0, 0.05, ly) * smoothstep(1.0, 0.95, ly);
        float tint = 0.90 + 0.16 * hash21(vec2(col, row));
        float grain = 0.96 + 0.04 * sin((p.x + y_shear) * 18.0 + sin(y_shear * 42.0));
        return base * tint * grain * mix(0.68, 1.0, col_seam * row_seam);
    } else if (u_mat_style == 11 || u_mat_style == 12) {
        // Offset 12"x24" rectangular tiles (1/2 or 1/3 running bond)
        float th = 0.3048;
        float tw = 0.6096;
        float row = floor(p.y / th);
        float denom = (u_mat_style == 11) ? 2.0 : 3.0;
        float xoff = mod(row, denom) * (tw / denom);
        vec2 g = vec2(fract((p.x + xoff) / tw), fract(p.y / th));
        float gx = smoothstep(0.0, 0.018, g.x) * smoothstep(1.0, 0.982, g.x);
        float gy = smoothstep(0.0, 0.036, g.y) * smoothstep(1.0, 0.964, g.y);
        float tile_var = 0.94 + 0.10 * hash21(vec2(floor((p.x + xoff) / tw), row));
        return mix(vec3(0.75, 0.74, 0.71), base * tile_var, gx * gy);
    } else if (u_mat_style == 13) {
        // Flat-top hexagon tile lattice
        float a = 0.09;
        vec2 r = vec2(3.0 * a, 1.7320508 * a);
        vec2 h = r * 0.5;
        vec2 a_uv = mod(p, r) - h;
        vec2 b_uv = mod(p - h, r) - h;
        vec2 gv = (dot(a_uv, a_uv) < dot(b_uv, b_uv)) ? a_uv : b_uv;
        vec2 id = floor((p - gv) / h + 0.5);
        float d_edge = max(abs(gv.y), abs(gv.x) * 0.8660254 + abs(gv.y) * 0.5);
        float hex_norm = d_edge / (0.8660254 * a);
        float tile_mask = 1.0 - smoothstep(0.91, 0.98, hex_norm);
        float tile_var = 0.94 + 0.10 * hash21(id);
        return mix(vec3(0.74, 0.73, 0.70), base * tile_var, tile_mask);
    } else if (u_mat_style == 14) {
        // Basketweave tile (12" alternating paired 6"x12" blocks)
        float block = 0.3048;
        vec2 bi = floor(p / block);
        vec2 bf = fract(p / block);
        float orient = mod(bi.x + bi.y, 2.0);
        float outer_g = smoothstep(0.0, 0.035, bf.x) * smoothstep(1.0, 0.965, bf.x)
                      * smoothstep(0.0, 0.035, bf.y) * smoothstep(1.0, 0.965, bf.y);
        float split_c = (orient < 0.5) ? bf.y : bf.x;
        float inner_g = smoothstep(0.0, 0.035, abs(split_c - 0.5));
        float sub_idx = step(0.5, split_c);
        float tile_var = 0.94 + 0.10 * hash21(bi * 2.0 + vec2(sub_idx, orient));
        return mix(vec3(0.75, 0.74, 0.71), base * tile_var, outer_g * inner_g);
    } else if (u_mat_style == 15) {
        // Plush carpet with fine tuft stipple & subtle directional nap
        float tuft_a = hash21(floor(p * 42.0));
        float tuft_b = hash21(floor(p * 95.0));
        float nap = 0.97 + 0.04 * sin(p.x * 2.4 + p.y * 1.7);
        return base * nap * (0.93 + 0.09 * tuft_a + 0.05 * tuft_b);
    } else if (u_mat_style == 16) {
        // Berber weave carpet with staggered loop rows
        float row_h = 0.075;
        float dash_w = 0.11;
        float row = floor(p.y / row_h);
        float xoff = mod(row, 2.0) * (dash_w * 0.5);
        vec2 c = vec2(fract((p.x + xoff) / dash_w), fract(p.y / row_h));
        float loop_shade = smoothstep(0.0, 0.16, c.x) * smoothstep(1.0, 0.84, c.x)
                         * smoothstep(0.0, 0.22, c.y) * smoothstep(1.0, 0.78, c.y);
        float fiber = 0.94 + 0.10 * hash21(floor(p * 55.0));
        return base * fiber * mix(0.84, 1.04, loop_shade);
    } else if (u_mat_style == 17) {
        // Wide LVP / laminate vinyl planks (7" x 48")
        float plank_w = 0.1778;
        float plank_l = 1.2192;
        float row = floor(p.y / plank_w);
        float xoff = mod(row, 4.0) * (plank_l * 0.25);
        float px = fract((p.x + xoff) / plank_l);
        float py = fract(p.y / plank_w);
        float seam = smoothstep(0.0, 0.025, py) * smoothstep(1.0, 0.975, py)
                   * smoothstep(0.0, 0.010, px) * smoothstep(1.0, 0.990, px);
        float tint = 0.94 + 0.10 * hash21(vec2(floor((p.x + xoff) / plank_l), row));
        float grain = 0.98 + 0.02 * sin(p.x * 22.0 + sin(p.y * 34.0) * 0.8);
        return base * tint * grain * mix(0.76, 1.0, seam);
    } else if (u_mat_style == 18) {
        // Fine furniture wood (seamless warped grain rings + subtle pore sheen)
        vec3 wp = v_world_pos * (3.2 / max(u_pattern_scale, 0.1));
        float coord = wp.x + wp.z * 0.35;
        float warp = fbm2(vec2(wp.x * 1.4, wp.y * 1.4 + wp.z)) * 3.8;
        float rings = 0.5 + 0.5 * sin((coord * 9.0) + warp * 4.5);
        float pores = value_noise(vec2(wp.x * 48.0, wp.y * 14.0 + wp.z * 18.0));
        vec3 dark_wood = base * 0.72;
        vec3 light_wood = base * 1.12;
        rough_mod = (rings - 0.5) * 0.08 + (pores - 0.5) * 0.06;
        return mix(dark_wood, light_wood, rings * 0.7 + pores * 0.3);
    } else if (u_mat_style == 19) {
        // Woven upholstery / linen fabric (crisscross warp & weft threads)
        vec2 fp = v_world_pos.xy + vec2(v_world_pos.z * 0.85, -v_world_pos.z * 0.65);
        vec2 fuv = fp * (95.0 / max(u_pattern_scale, 0.1));
        float warp = 0.5 + 0.5 * sin(fuv.x * PI);
        float weft = 0.5 + 0.5 * sin(fuv.y * PI);
        float slub = 0.93 + 0.14 * value_noise(fp * 28.0);
        float weave = mix(0.86, 1.06, 0.5 * (warp + weft));
        rough_mod = 0.05;
        return base * weave * slub;
    } else if (u_mat_style == 20) {
        // Pebbled full-grain leather with soft patina
        vec2 lp = (v_world_pos.xy + vec2(v_world_pos.z)) * (26.0 / max(u_pattern_scale, 0.1));
        float pebble = value_noise(lp * 2.8) * 0.65 + value_noise(lp * 6.5) * 0.35;
        float patina = 0.92 + 0.14 * fbm2(lp * 0.35);
        rough_mod = (pebble - 0.5) * 0.16;
        return base * patina * mix(0.90, 1.07, pebble);
    } else if (u_mat_style == 21) {
        // Polished marble with domain-warped organic veins
        vec2 mp = (v_world_pos.xy + vec2(v_world_pos.z * 0.7, -v_world_pos.z * 0.5))
                * (1.6 / max(u_pattern_scale, 0.1));
        float w1 = fbm2(mp);
        float w2 = fbm2(mp * 2.2 + vec2(w1 * 1.9, -w1 * 1.4));
        float vein = pow(1.0 - abs(sin((mp.x * 2.4 + mp.y * 1.3 + w2 * 3.6) * 2.0)), 6.0);
        vec3 vein_col = mix(base * 0.54, vec3(0.42, 0.44, 0.48), 0.35);
        rough_mod = vein * 0.08;
        return mix(base, vein_col, vein * 0.68);
    } else if (u_mat_style == 22) {
        // Speckled granite / quartz mineral aggregate
        vec2 gp = (v_world_pos.xy + vec2(v_world_pos.z * 0.9))
                * (22.0 / max(u_pattern_scale, 0.1));
        float f1 = value_noise(gp * 2.4);
        float f2 = hash21(floor(gp * 6.0));
        float fleck_dark = step(0.84, f2);
        float fleck_light = step(0.90, hash21(floor(gp * 5.0 + vec2(9.2, 4.1))));
        vec3 col = base * (0.91 + 0.16 * f1);
        col = mix(col, base * 0.45, fleck_dark * 0.55);
        col = mix(col, min(base * 1.28, vec3(1.0)), fleck_light * 0.45);
        return col;
    } else if (u_mat_style == 23) {
        // Brushed stainless / architectural metal (fine linear micro-brush)
        vec2 bp = (v_world_pos.xy + vec2(v_world_pos.z * 0.6))
                * (40.0 / max(u_pattern_scale, 0.1));
        float brush = value_noise(vec2(bp.x * 0.35, bp.y * 14.0));
        rough_mod = (brush - 0.5) * 0.08;
        return base * (0.94 + 0.10 * brush);
    } else if (u_mat_style == 24) {
        // Vitreous porcelain / smooth glazed ceramic
        float glaze = 0.985 + 0.025 * fbm2((v_world_pos.xy + v_world_pos.z) * 2.0);
        return base * glaze;
    } else if (u_mat_style == 25) {
        // Organic plant foliage shading
        vec2 fp2 = (v_world_pos.xy + vec2(v_world_pos.z)) * 9.0;
        float leaf_var = 0.84 + 0.30 * fbm2(fp2);
        return base * leaf_var;
    } else if (u_mat_style == 26) {
        // Residential lawn grass with multi-scale fBm mottling and fine blade stipple
        float macro = fbm2(p * 0.45);
        float clump = fbm2(p * 2.8 + vec2(5.3, 1.7));
        float blades = hash21(floor(p * 36.0));
        vec3 warm_tint = mix(vec3(0.92, 0.96, 0.86), vec3(1.06, 1.03, 0.88), macro);
        rough_mod = (1.0 - blades) * 0.06;
        return base * warm_tint * (0.84 + 0.24 * clump) * (0.90 + 0.16 * blades);
    }
    return base * (0.985 + 0.025 * hash21(floor(p * 12.0)));
}

float calc_shadow(vec4 light_pos, vec3 n, vec3 l) {
    vec3 proj = light_pos.xyz / max(light_pos.w, 0.0001);
    proj = proj * 0.5 + 0.5;
    if (proj.z > 1.0 || proj.x < 0.0 || proj.x > 1.0 || proj.y < 0.0 || proj.y > 1.0) {
        return 0.0;
    }
    float bias = max(0.0018 * (1.0 - max(dot(n, l), 0.0)), 0.0005);
    vec2 texel = 1.0 / vec2(textureSize(u_shadow_map, 0));
    float shadow = 0.0;
    if (u_quality_tier >= 2) {
        const vec2 POISSON[16] = vec2[16](
            vec2(-0.94201624, -0.39906216), vec2( 0.94558609, -0.76890725),
            vec2(-0.09418410, -0.92938870), vec2( 0.34495938,  0.29387760),
            vec2(-0.91588581,  0.45771432), vec2(-0.81544232, -0.87912464),
            vec2(-0.38277543,  0.27676845), vec2( 0.97484398,  0.75648379),
            vec2( 0.44323325, -0.97511554), vec2( 0.53742981, -0.47373420),
            vec2(-0.26496911, -0.41893023), vec2( 0.79197514,  0.19090188),
            vec2(-0.24188840,  0.99706507), vec2(-0.81409955,  0.91437590),
            vec2( 0.19984126,  0.78641367), vec2( 0.14383161, -0.14100790)
        );
        float ang = fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233))) * 43758.5453) * 6.283185;
        float ca = cos(ang);
        float sa = sin(ang);
        mat2 rot = mat2(ca, -sa, sa, ca);
        for (int i = 0; i < 16; ++i) {
            vec2 off = (rot * POISSON[i]) * texel * 2.15;
            float d = texture(u_shadow_map, proj.xy + off).r;
            shadow += (proj.z - bias > d) ? 1.0 : 0.0;
        }
        return shadow / 16.0;
    } else if (u_quality_tier == 1) {
        for (int x = -1; x <= 1; ++x) {
            for (int y = -1; y <= 1; ++y) {
                float d = texture(u_shadow_map, proj.xy + vec2(x, y) * texel).r;
                shadow += (proj.z - bias > d) ? 1.0 : 0.0;
            }
        }
        return shadow / 9.0;
    }
    const vec2 TAPS4[4] = vec2[4](
        vec2(-0.5, -0.5), vec2(0.5, -0.5), vec2(-0.5, 0.5), vec2(0.5, 0.5)
    );
    for (int i = 0; i < 4; ++i) {
        float d = texture(u_shadow_map, proj.xy + TAPS4[i] * texel).r;
        shadow += (proj.z - bias > d) ? 1.0 : 0.0;
    }
    return shadow * 0.25;
}

float distribution_ggx(vec3 n, vec3 h, float roughness) {
    float a = max(roughness * roughness, 0.002);
    float a2 = a * a;
    float ndoth = max(dot(n, h), 0.0);
    float ndoth2 = ndoth * ndoth;
    float denom = (ndoth2 * (a2 - 1.0) + 1.0);
    return a2 / max(PI * denom * denom, 1e-5);
}

float geometry_schlick_ggx(float ndotv, float roughness) {
    float r = roughness + 1.0;
    float k = (r * r) / 8.0;
    return ndotv / max(ndotv * (1.0 - k) + k, 1e-5);
}

float geometry_smith(vec3 n, vec3 v, vec3 l, float roughness) {
    float ndotv = max(dot(n, v), 0.0);
    float ndotl = max(dot(n, l), 0.0);
    return geometry_schlick_ggx(ndotv, roughness) * geometry_schlick_ggx(ndotl, roughness);
}

vec3 fresnel_schlick(float cos_theta, vec3 f0) {
    return f0 + (vec3(1.0) - f0) * pow(clamp(1.0 - cos_theta, 0.0, 1.0), 5.0);
}

vec3 fresnel_schlick_roughness(float cos_theta, vec3 f0, float roughness) {
    return f0 + (max(vec3(1.0 - roughness), f0) - f0) * pow(clamp(1.0 - cos_theta, 0.0, 1.0), 5.0);
}

vec3 env_radiance(vec3 r_dir, vec3 sun_dir) {
    float sky_mix = clamp(r_dir.z * 0.5 + 0.5, 0.0, 1.0);
    float golden = smoothstep(0.36, 0.06, sun_dir.z) * smoothstep(-0.14, 0.02, sun_dir.z);
    float night = smoothstep(0.06, -0.14, sun_dir.z);
    vec3 ground_col = mix(vec3(0.42, 0.41, 0.36), vec3(0.11, 0.12, 0.16), night);
    vec3 horizon_col = mix(mix(vec3(0.84, 0.87, 0.90), vec3(0.98, 0.62, 0.38), golden), vec3(0.09, 0.13, 0.24), night);
    vec3 zenith_col = mix(mix(vec3(0.40, 0.62, 0.88), vec3(0.24, 0.36, 0.62), golden), vec3(0.03, 0.05, 0.12), night);
    vec3 col = (r_dir.z >= 0.0)
        ? mix(horizon_col, zenith_col, pow(clamp(r_dir.z, 0.0, 1.0), 0.52))
        : mix(ground_col, horizon_col, smoothstep(-0.35, 0.05, r_dir.z));
    float sun_glint = pow(max(dot(r_dir, sun_dir), 0.0), 32.0) * mix(0.62, 0.08, night);
    vec3 glint_col = mix(vec3(1.0, 0.95, 0.85), vec3(1.0, 0.56, 0.28), golden);
    return col * mix(0.82, 1.08, sky_mix) + glint_col * sun_glint;
}

void main() {
    float sec_dist = dot(u_section_plane.xyz, v_world_pos) - u_section_plane.w;
    if (u_section_enabled != 0 && sec_dist > 0.0) {
        discard;
    }
    vec3 n = normalize(v_world_normal);
    if (!gl_FrontFacing) {
        n = -n;
    }
    vec3 v = normalize(u_cam_pos - v_world_pos);
    vec3 l = normalize(u_sun_dir);

    float alpha = (u_alpha_override < 0.99) ? u_alpha_override : u_base_color.a;
    float rim = pow(1.0 - max(dot(n, v), 0.0), 2.2);
    if (u_mat_style == 7 || alpha < 0.99) {
        float fresnel = pow(1.0 - max(dot(n, v), 0.0), 3.0);
        vec3 glass_col = mix(u_base_color.rgb, env_radiance(reflect(-v, n), l), fresnel * 0.68);
        float spec = pow(max(dot(n, normalize(l + v)), 0.0), 96.0) * 0.72;
        vec3 tinted = glass_col + vec3(spec);
        if (u_highlight_mode == 2) {
            tinted = mix(tinted, vec3(0.98, 0.56, 0.14), 0.25 + 0.45 * rim);
        } else if (u_highlight_mode == 1) {
            tinted = mix(tinted, vec3(0.24, 0.62, 0.98), 0.18 + 0.32 * rim);
        }
        frag_color = vec4(tinted, clamp(alpha + fresnel * 0.32, 0.15, 0.86));
        frag_normal = vec4(0.5, 0.5, 0.5, 0.0);
        return;
    }

    vec3 geom_n = n;
    vec2 p_tex = rotate2d(v_uv, u_pattern_rot_deg) / max(u_pattern_scale, 0.1);
    float rough_mod = 0.0;
    vec3 albedo = procedural_albedo(u_base_color.rgb, v_uv, geom_n, rough_mod);
    float roughness = clamp(u_roughness + rough_mod, 0.06, 0.98);
    if (u_render_style == 0 && u_has_roughness_tex != 0) {
        roughness = clamp(texture(u_roughness_tex, p_tex).r, 0.06, 0.98);
    }
    if (u_render_style == 0 && u_has_normal_tex != 0) {
        vec3 map_n = texture(u_normal_tex, p_tex).xyz * 2.0 - 1.0;
        // RGBA8 uploads top-to-bottom (v=0 is top row), so negate OpenGL +Y normal.y to match +v.
        map_n.y = -map_n.y;
        n = perturb_normal_cotangent(geom_n, v_world_pos, p_tex, map_n);
    }
    float metallic = clamp(u_metallic, 0.0, 1.0);

    float shadow = (u_render_style == 2) ? 0.0 : calc_shadow(v_light_pos, geom_n, l);
    float ndotl = max(dot(n, l), 0.0);
    float ndotv = max(dot(n, v), 1e-4);

    // Cook-Torrance direct sun BRDF
    vec3 f0 = mix(vec3(0.04), albedo, metallic);
    vec3 h_vec = normalize(l + v);
    float ndf = distribution_ggx(n, h_vec, roughness);
    float geom = geometry_smith(n, v, l, roughness);
    vec3 fres = fresnel_schlick(max(dot(h_vec, v), 0.0), f0);
    vec3 spec_num = ndf * geom * fres;
    float spec_den = 4.0 * ndotv * max(ndotl, 0.001);
    vec3 specular = (spec_num / spec_den) * ndotl;
    vec3 kd = (vec3(1.0) - fres) * (1.0 - metallic);
    vec3 sun_radiance;
    vec3 hemi;
    {
        float golden = smoothstep(0.36, 0.06, l.z) * smoothstep(-0.14, 0.02, l.z);
        float night = smoothstep(0.06, -0.14, l.z);
        vec3 s_day = vec3(1.05, 0.99, 0.90) * 1.48;
        vec3 s_gold = vec3(1.12, 0.66, 0.34) * 1.15;
        vec3 s_night = vec3(0.24, 0.32, 0.52) * 0.14;
        sun_radiance = mix(mix(s_day, s_gold, golden), s_night, night);
        float sun_up = smoothstep(-0.04, 0.10, l.z);
        sun_radiance *= mix(0.18, 1.0, sun_up);
        vec3 h_gnd = mix(vec3(0.33, 0.33, 0.35), vec3(0.09, 0.10, 0.15), night);
        vec3 h_sky = mix(mix(vec3(0.58, 0.65, 0.76), vec3(0.62, 0.48, 0.50), golden), vec3(0.14, 0.20, 0.34), night);
        hemi = mix(h_gnd, h_sky, n.z * 0.5 + 0.5);
    }
    vec3 direct_lit = (kd * (albedo / PI) * ndotl + specular) * sun_radiance * (1.0 - shadow * 0.72);

    // Hemisphere diffuse + upgraded Fresnel sky/ground-bounce reflections
    vec3 env_f = fresnel_schlick_roughness(ndotv, f0, roughness);
    vec3 kd_env = (vec3(1.0) - env_f) * (1.0 - metallic);
    vec3 refl_dir = normalize(mix(reflect(-v, n), n, roughness * roughness));
    float refl_gain = (u_quality_tier >= 2) ? mix(1.05, 0.24, roughness) : mix(0.85, 0.18, roughness);
    vec3 env_spec = env_radiance(refl_dir, l) * env_f * refl_gain;
    // Subtle sheen on soft woven fabrics at grazing angles
    float cloth_sheen = (u_mat_style == 19) ? pow(1.0 - ndotv, 3.0) * 0.10 : 0.0;
    vec3 lit = direct_lit + kd_env * albedo * hemi * mix(0.76, 0.52, u_dusk_factor) + env_spec + albedo * cloth_sheen;

    // Interior artificial point lights (skipped in Sketch/Blueprint style)
    if (u_render_style != 2 && u_num_point_lights > 0) {
        int light_count = min(u_num_point_lights, MAX_POINT_LIGHTS);
        for (int i = 0; i < light_count; ++i) {
            vec3 to_l = u_point_light_pos[i].xyz - v_world_pos;
            float dist_sq = dot(to_l, to_l);
            float range = max(u_point_light_pos[i].w, 0.25);
            if (dist_sq >= range * range) {
                continue;
            }
            float dist = sqrt(max(dist_sq, 1e-4));
            vec3 lp = to_l / dist;
            float ndotl_p = max(dot(n, lp), 0.0);
            if (ndotl_p <= 0.0) {
                continue;
            }
            float ratio = dist / range;
            float win = clamp(1.0 - ratio * ratio * ratio * ratio, 0.0, 1.0);
            float att = (win * win) / (dist_sq + 0.35);
            vec3 hp = normalize(lp + v);
            float ndf_p = distribution_ggx(n, hp, roughness);
            float geom_p = geometry_smith(n, v, lp, roughness);
            vec3 fres_p = fresnel_schlick(max(dot(hp, v), 0.0), f0);
            vec3 spec_p = (ndf_p * geom_p * fres_p) / max(4.0 * ndotv * ndotl_p, 0.001) * ndotl_p;
            vec3 kd_p = (vec3(1.0) - fres_p) * (1.0 - metallic);
            lit += (kd_p * (albedo / PI) * ndotl_p + spec_p) * u_point_light_col[i].rgb * att;
        }
    }
    if (u_render_style != 2) {
        // Emit HDR > 1.0 on interior fixtures so bloom forms soft halos at dusk/night
        float emissive_gain = mix(0.28, 0.95, u_dusk_factor);
        lit += clamp(u_emission * emissive_gain, vec3(0.0), vec3(3.2));
    }

    // Subtle atmospheric horizon haze at Standard/Studio quality
    if (u_quality_tier >= 1 && u_render_style != 2) {
        float cam_dist = length(v_world_pos - u_cam_pos);
        float haze = 1.0 - exp(-max(cam_dist - 32.0, 0.0) * 0.0085);
        float golden_h = smoothstep(0.36, 0.06, l.z) * smoothstep(-0.14, 0.02, l.z);
        float night_h = smoothstep(0.06, -0.14, l.z);
        vec3 haze_col = mix(mix(vec3(0.86, 0.89, 0.93), vec3(0.98, 0.62, 0.38), golden_h), vec3(0.09, 0.13, 0.24), night_h);
        lit = mix(lit, haze_col, clamp(haze * 0.65, 0.0, 0.65));
    }

    // Edge/crease accent via derivative discontinuity of geometric normal
    vec3 dnx = dFdx(geom_n);
    vec3 dny = dFdy(geom_n);
    float crease = clamp(length(dnx) + length(dny), 0.0, 1.0);
    float edge_strength = (u_render_style == 2) ? 0.80 : (u_render_style == 1 ? 0.36 : 0.16);
    vec3 ink = (u_render_style == 2) ? vec3(0.10, 0.22, 0.42) : vec3(0.15, 0.14, 0.13);
    lit = mix(lit, ink, smoothstep(0.22, 0.78, crease) * edge_strength);

    if (u_section_enabled != 0 && !gl_FrontFacing) {
        lit = mix(lit, vec3(0.22, 0.23, 0.25), 0.55);
    }
    if (u_section_enabled != 0 && abs(sec_dist) < 0.015) {
        lit = mix(lit, vec3(0.12, 0.55, 0.82), 0.65);
    }

    if (u_highlight_mode == 2) {
        lit = mix(lit, vec3(0.98, 0.56, 0.14), 0.18 + 0.52 * rim);
    } else if (u_highlight_mode == 1) {
        lit = mix(lit, vec3(0.24, 0.62, 0.98), 0.12 + 0.35 * rim);
    }

    frag_color = vec4(lit, 1.0);
    // Write the geometric normal so half-res SSAO and screen-space crease ink respond
    // to real 3D geometry rather than normal-map micro-bevels (such as metal siding ribs).
    frag_normal = vec4(normalize(geom_n) * 0.5 + 0.5, 1.0);
}
"#;

pub const GROUND_VERT: &str = r#"#version 330 core
layout (location = 0) in vec2 a_pos;

uniform mat4 u_vp;
uniform mat4 u_light_vp;
uniform vec3 u_ground_origin;
uniform float u_ground_half_extent;

out vec3 v_world_pos;
out vec4 v_light_pos;

void main() {
    vec4 world_pos = vec4(
        u_ground_origin.x + a_pos.x * u_ground_half_extent,
        u_ground_origin.y + a_pos.y * u_ground_half_extent,
        u_ground_origin.z,
        1.0
    );
    v_world_pos = world_pos.xyz;
    v_light_pos = u_light_vp * world_pos;
    gl_Position = u_vp * world_pos;
}
"#;

pub const GROUND_FRAG: &str = r#"#version 330 core
in vec3 v_world_pos;
in vec4 v_light_pos;

layout (location = 0) out vec4 frag_color;
layout (location = 1) out vec4 frag_normal;

uniform sampler2D u_shadow_map;
uniform sampler2D u_albedo_tex;
uniform int u_has_albedo_tex;
uniform sampler2D u_normal_tex;
uniform int u_has_normal_tex;
uniform sampler2D u_roughness_tex;
uniform int u_has_roughness_tex;
uniform vec3 u_cam_pos;
uniform vec3 u_sun_dir;
uniform int u_render_style;
uniform int u_quality_tier;
uniform float u_dusk_factor;

const float PI = 3.14159265359;

float hash21(vec2 p) {
    p = fract(p * vec2(123.34, 456.21));
    p += dot(p, p + 45.32);
    return fract(p.x * p.y);
}

float value_noise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    vec2 u = f * f * (3.0 - 2.0 * f);
    float a = hash21(i);
    float b = hash21(i + vec2(1.0, 0.0));
    float c = hash21(i + vec2(0.0, 1.0));
    float d = hash21(i + vec2(1.0, 1.0));
    return mix(mix(a, b, u.x), mix(c, d, u.x), u.y);
}

float fbm2(vec2 p) {
    float v = 0.0;
    float a = 0.5;
    for (int i = 0; i < 4; ++i) {
        v += a * value_noise(p);
        p = p * 2.03 + vec2(17.1, 31.7);
        a *= 0.5;
    }
    return v;
}

vec2 rotate2d(vec2 p, float deg) {
    float r = radians(deg);
    float c = cos(r);
    float s = sin(r);
    return vec2(c * p.x - s * p.y, s * p.x + c * p.y);
}

float calc_shadow(vec4 light_pos, vec3 n, vec3 l) {
    vec3 proj = light_pos.xyz / max(light_pos.w, 0.0001);
    proj = proj * 0.5 + 0.5;
    if (proj.z > 1.0 || proj.x < 0.0 || proj.x > 1.0 || proj.y < 0.0 || proj.y > 1.0) {
        return 0.0;
    }
    float bias = max(0.0018 * (1.0 - max(dot(n, l), 0.0)), 0.0005);
    vec2 texel = 1.0 / vec2(textureSize(u_shadow_map, 0));
    float shadow = 0.0;
    if (u_quality_tier >= 2) {
        const vec2 POISSON[16] = vec2[16](
            vec2(-0.94201624, -0.39906216), vec2( 0.94558609, -0.76890725),
            vec2(-0.09418410, -0.92938870), vec2( 0.34495938,  0.29387760),
            vec2(-0.91588581,  0.45771432), vec2(-0.81544232, -0.87912464),
            vec2(-0.38277543,  0.27676845), vec2( 0.97484398,  0.75648379),
            vec2( 0.44323325, -0.97511554), vec2( 0.53742981, -0.47373420),
            vec2(-0.26496911, -0.41893023), vec2( 0.79197514,  0.19090188),
            vec2(-0.24188840,  0.99706507), vec2(-0.81409955,  0.91437590),
            vec2( 0.19984126,  0.78641367), vec2( 0.14383161, -0.14100790)
        );
        float ang = fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233))) * 43758.5453) * 6.283185;
        float ca = cos(ang);
        float sa = sin(ang);
        mat2 rot = mat2(ca, -sa, sa, ca);
        for (int i = 0; i < 16; ++i) {
            vec2 off = (rot * POISSON[i]) * texel * 2.15;
            float d = texture(u_shadow_map, proj.xy + off).r;
            shadow += (proj.z - bias > d) ? 1.0 : 0.0;
        }
        return shadow / 16.0;
    } else if (u_quality_tier == 1) {
        for (int x = -1; x <= 1; ++x) {
            for (int y = -1; y <= 1; ++y) {
                float d = texture(u_shadow_map, proj.xy + vec2(x, y) * texel).r;
                shadow += (proj.z - bias > d) ? 1.0 : 0.0;
            }
        }
        return shadow / 9.0;
    }
    const vec2 TAPS4[4] = vec2[4](
        vec2(-0.5, -0.5), vec2(0.5, -0.5), vec2(-0.5, 0.5), vec2(0.5, 0.5)
    );
    for (int i = 0; i < 4; ++i) {
        float d = texture(u_shadow_map, proj.xy + TAPS4[i] * texel).r;
        shadow += (proj.z - bias > d) ? 1.0 : 0.0;
    }
    return shadow * 0.25;
}

float distribution_ggx(vec3 n, vec3 h, float roughness) {
    float a = max(roughness * roughness, 0.002);
    float a2 = a * a;
    float ndoth = max(dot(n, h), 0.0);
    float ndoth2 = ndoth * ndoth;
    float denom = (ndoth2 * (a2 - 1.0) + 1.0);
    return a2 / max(PI * denom * denom, 1e-5);
}

float geometry_schlick_ggx(float ndotv, float roughness) {
    float r = roughness + 1.0;
    float k = (r * r) / 8.0;
    return ndotv / max(ndotv * (1.0 - k) + k, 1e-5);
}

float geometry_smith(vec3 n, vec3 v, vec3 l, float roughness) {
    float ndotv = max(dot(n, v), 0.0);
    float ndotl = max(dot(n, l), 0.0);
    return geometry_schlick_ggx(ndotv, roughness) * geometry_schlick_ggx(ndotl, roughness);
}

vec3 fresnel_schlick(float cos_theta, vec3 f0) {
    return f0 + (vec3(1.0) - f0) * pow(clamp(1.0 - cos_theta, 0.0, 1.0), 5.0);
}

void main() {
    float dist_xy = length(v_world_pos.xy - u_cam_pos.xy);
    float fade = exp(-max(dist_xy - 18.0, 0.0) * 0.025);
    float golden_g = smoothstep(0.36, 0.06, u_sun_dir.z) * smoothstep(-0.14, 0.02, u_sun_dir.z);
    float night_g = smoothstep(0.06, -0.14, u_sun_dir.z);
    vec3 sky_horizon = mix(mix(vec3(0.86, 0.89, 0.93), vec3(0.98, 0.62, 0.38), golden_g), vec3(0.09, 0.13, 0.24), night_g);
    vec3 horizon = (u_render_style == 2) ? vec3(0.16, 0.31, 0.50) : sky_horizon;

    if (u_render_style == 2) {
        vec3 base_g = vec3(0.14, 0.26, 0.43);
        vec2 grid = abs(fract(v_world_pos.xy - 0.5) - 0.5) / max(fwidth(v_world_pos.xy), vec2(0.001));
        float line = 1.0 - min(min(grid.x, grid.y), 1.0);
        vec3 col = mix(base_g, base_g * 0.84, line * 0.35 * fade);
        col = mix(horizon, col, fade);
        frag_color = vec4(col, 1.0);
        frag_normal = vec4(0.5, 0.5, 1.0, 0.75);
        return;
    }

    vec3 n = vec3(0.0, 0.0, 1.0);
    vec3 albedo;
    float roughness = 0.90;
    if (u_render_style == 1) {
        albedo = vec3(0.88, 0.87, 0.84);
        roughness = 0.92;
    } else {
        vec2 uv1 = v_world_pos.xy / 2.0;
        vec2 uv2 = rotate2d(v_world_pos.xy, 37.0) / 6.2 + vec2(0.41, 0.73);
        float m1 = fbm2(v_world_pos.xy * 0.11 + vec2(3.1, 7.4));
        float m2 = fbm2(v_world_pos.xy * 0.37 - vec2(9.2, 2.8));
        vec3 macro_tint = mix(vec3(0.93, 0.97, 0.88), vec3(1.07, 1.03, 0.89), m1)
                        * (0.86 + 0.26 * m2);
        if (u_has_albedo_tex != 0) {
            vec3 t1 = texture(u_albedo_tex, uv1).rgb;
            vec3 t2 = texture(u_albedo_tex, uv2).rgb;
            albedo = mix(t1, t2, 0.38) * macro_tint;
        } else {
            float clump = fbm2(uv1 * 2.8 + vec2(5.3, 1.7));
            float blades = hash21(floor(uv1 * 36.0));
            albedo = vec3(0.31, 0.43, 0.22) * macro_tint * (0.84 + 0.24 * clump)
                   * (0.90 + 0.16 * blades);
        }
        if (u_has_roughness_tex != 0) {
            float r1 = texture(u_roughness_tex, uv1).r;
            float r2 = texture(u_roughness_tex, uv2).r;
            roughness = clamp(mix(r1, r2, 0.38), 0.70, 0.98);
        }
        if (u_has_normal_tex != 0) {
            float norm_atten = 1.0 - smoothstep(10.0, 35.0, dist_xy);
            if (norm_atten > 0.01) {
                vec3 map_n = texture(u_normal_tex, uv1).xyz * 2.0 - 1.0;
                // RGBA8 uploads top-to-bottom (v=0 top), so negate +Y to match world +Y.
                map_n.y = -map_n.y;
                n = normalize(vec3(map_n.xy * 0.55 * norm_atten, max(map_n.z, 0.35)));
            }
        }
    }

    vec3 v = normalize(u_cam_pos - v_world_pos);
    vec3 l = normalize(u_sun_dir);
    float shadow = calc_shadow(v_light_pos, vec3(0.0, 0.0, 1.0), l);
    float ndotl = max(dot(n, l), 0.0);
    float ndotv = max(dot(n, v), 1e-4);

    vec3 f0 = vec3(0.04);
    vec3 h_vec = normalize(l + v);
    float ndf = distribution_ggx(n, h_vec, roughness);
    float geom = geometry_smith(n, v, l, roughness);
    vec3 fres = fresnel_schlick(max(dot(h_vec, v), 0.0), f0);
    vec3 spec_num = ndf * geom * fres;
    float spec_den = 4.0 * ndotv * max(ndotl, 0.001);
    vec3 specular = (spec_num / spec_den) * ndotl;
    vec3 kd = vec3(1.0) - fres;
    vec3 sun_radiance = mix(mix(vec3(1.05, 0.99, 0.90) * 1.48, vec3(1.12, 0.66, 0.34) * 1.15, golden_g), vec3(0.24, 0.32, 0.52) * 0.14, night_g);
    sun_radiance *= mix(0.18, 1.0, smoothstep(-0.04, 0.10, l.z));
    vec3 direct_lit = (kd * (albedo / PI) * ndotl + specular) * sun_radiance * (1.0 - shadow * 0.72);
    vec3 h_gnd = mix(vec3(0.33, 0.33, 0.35), vec3(0.09, 0.10, 0.15), night_g);
    vec3 h_sky = mix(mix(vec3(0.58, 0.65, 0.76), vec3(0.62, 0.48, 0.50), golden_g), vec3(0.14, 0.20, 0.34), night_g);
    vec3 hemi = mix(h_gnd, h_sky, n.z * 0.5 + 0.5);
    vec3 lit = direct_lit + kd * albedo * hemi * mix(0.76, 0.52, u_dusk_factor);
    lit = mix(horizon, lit, fade);

    frag_color = vec4(lit, 1.0);
    // Flat +Z geometric normal with alpha 0.75 enables SSAO contact darkening without crease ink.
    frag_normal = vec4(0.5, 0.5, 1.0, 0.75);
}
"#;

pub const POST_VERT: &str = r#"#version 330 core
out vec2 v_uv;

void main() {
    const vec2 POS[3] = vec2[3](
        vec2(-1.0, -1.0),
        vec2( 3.0, -1.0),
        vec2(-1.0,  3.0)
    );
    vec2 p = POS[gl_VertexID];
    v_uv = p * 0.5 + 0.5;
    gl_Position = vec4(p, 0.0, 1.0);
}
"#;

pub const SSAO_FRAG: &str = r#"#version 330 core
in vec2 v_uv;
out float frag_ao;

uniform sampler2D u_depth_tex;
uniform sampler2D u_normal_tex;
uniform mat4 u_vp;
uniform mat4 u_inv_vp;
uniform vec3 u_cam_pos;
uniform float u_radius_m;
uniform float u_bias_m;

const vec3 KERNEL[16] = vec3[16](
    vec3( 0.04,  0.03, 0.12),
    vec3(-0.08,  0.06, 0.18),
    vec3( 0.11, -0.09, 0.22),
    vec3(-0.14, -0.10, 0.26),
    vec3( 0.21,  0.04, 0.20),
    vec3(-0.05,  0.24, 0.24),
    vec3( 0.06, -0.26, 0.28),
    vec3(-0.27,  0.12, 0.31),
    vec3( 0.32, -0.18, 0.35),
    vec3(-0.18, -0.34, 0.38),
    vec3( 0.38,  0.25, 0.42),
    vec3(-0.36,  0.32, 0.45),
    vec3( 0.12,  0.48, 0.48),
    vec3(-0.46, -0.22, 0.52),
    vec3( 0.52, -0.35, 0.55),
    vec3(-0.28,  0.56, 0.62)
);

vec3 world_from_uv_depth(vec2 uv, float depth) {
    vec4 clip = vec4(uv * 2.0 - 1.0, depth * 2.0 - 1.0, 1.0);
    vec4 world = u_inv_vp * clip;
    return world.xyz / max(abs(world.w), 1e-5);
}

void main() {
    vec2 depth_size = vec2(textureSize(u_depth_tex, 0));
    vec2 center_uv = (floor(v_uv * depth_size) + 0.5) / depth_size;
    vec4 n_sample = texture(u_normal_tex, center_uv);
    if (n_sample.a < 0.5) {
        frag_ao = 1.0;
        return;
    }
    float center_depth = texture(u_depth_tex, center_uv).r;
    if (center_depth >= 0.9999) {
        frag_ao = 1.0;
        return;
    }

    vec3 pos = world_from_uv_depth(center_uv, center_depth);
    float view_dist = length(pos - u_cam_pos);
    float adaptive_bias = max(u_bias_m, view_dist * 0.0025);
    vec3 n = normalize(n_sample.xyz * 2.0 - 1.0);
    vec3 helper = (abs(n.z) < 0.9) ? vec3(0.0, 0.0, 1.0) : vec3(1.0, 0.0, 0.0);
    vec3 t0 = normalize(cross(helper, n));
    vec3 b0 = cross(n, t0);

    float angle = fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233))) * 43758.5453) * 6.2831853;
    float ca = cos(angle);
    float sa = sin(angle);
    vec3 tangent = t0 * ca + b0 * sa;
    vec3 bitangent = -t0 * sa + b0 * ca;
    mat3 tbn = mat3(tangent, bitangent, n);

    float occlusion = 0.0;
    for (int i = 0; i < 16; ++i) {
        vec3 sample_pos = pos + (tbn * KERNEL[i]) * u_radius_m;
        vec4 offset_clip = u_vp * vec4(sample_pos, 1.0);
        vec3 offset_ndc = offset_clip.xyz / max(abs(offset_clip.w), 1e-5);
        vec2 raw_uv = offset_ndc.xy * 0.5 + 0.5;
        if (raw_uv.x < 0.0 || raw_uv.x > 1.0 || raw_uv.y < 0.0 || raw_uv.y > 1.0) {
            continue;
        }
        vec2 sample_uv = (floor(raw_uv * depth_size) + 0.5) / depth_size;
        float sample_depth = texture(u_depth_tex, sample_uv).r;
        if (sample_depth >= 0.9999) {
            continue;
        }
        vec3 occ_pos = world_from_uv_depth(sample_uv, sample_depth);
        vec3 diff = occ_pos - pos;
        float dist_to_occ = length(diff);
        float normal_proj = dot(diff, n);
        float range_check = 1.0 - smoothstep(u_radius_m * 0.35, u_radius_m * 1.15, dist_to_occ);
        if (normal_proj > adaptive_bias && dist_to_occ < u_radius_m) {
            occlusion += range_check;
        }
    }

    float dist_fade = 1.0 - smoothstep(35.0, 75.0, view_dist);
    float raw_ao = clamp(1.0 - (occlusion / 16.0) * 1.35, 0.18, 1.0);
    frag_ao = mix(1.0, raw_ao, dist_fade);
}
"#;

pub const SSAO_BLUR_FRAG: &str = r#"#version 330 core
in vec2 v_uv;
out float frag_ao;

uniform sampler2D u_ssao_tex;
uniform sampler2D u_depth_tex;
uniform vec2 u_texel_size;

void main() {
    float center_ao = texture(u_ssao_tex, v_uv).r;
    float center_d = texture(u_depth_tex, v_uv).r;
    float sum = 0.0;
    float w_sum = 0.0;
    for (int x = -1; x <= 1; ++x) {
        for (int y = -1; y <= 1; ++y) {
            vec2 suv = clamp(v_uv + vec2(float(x), float(y)) * u_texel_size, vec2(0.0), vec2(1.0));
            float ao = texture(u_ssao_tex, suv).r;
            float d = texture(u_depth_tex, suv).r;
            float w = exp(-abs(d - center_d) * 450.0);
            sum += ao * w;
            w_sum += w;
        }
    }
    frag_ao = (w_sum > 1e-4) ? (sum / w_sum) : center_ao;
}
"#;

pub const BLOOM_EXTRACT_FRAG: &str = r#"#version 330 core
in vec2 v_uv;
out vec4 frag_color;

uniform sampler2D u_color_tex;

void main() {
    vec3 c = max(texture(u_color_tex, v_uv).rgb, vec3(0.0));
    float lum = dot(c, vec3(0.2126, 0.7152, 0.0722));
    float threshold = 1.05;
    float knee = 0.45;
    float soft = clamp(lum - threshold + knee, 0.0, 2.0 * knee);
    soft = (soft * soft) / max(4.0 * knee, 1e-4);
    float contrib = max(soft, lum - threshold) / max(lum, 1e-4);
    frag_color = vec4(c * clamp(contrib, 0.0, 1.0), 1.0);
}
"#;

pub const BLOOM_BLUR_FRAG: &str = r#"#version 330 core
in vec2 v_uv;
out vec4 frag_color;

uniform sampler2D u_tex;
uniform vec2 u_dir;
uniform vec2 u_texel_size;

void main() {
    const float W[5] = float[5](0.227027, 0.1945946, 0.1216216, 0.054054, 0.016216);
    vec3 acc = texture(u_tex, v_uv).rgb * W[0];
    vec2 step_uv = u_dir * u_texel_size;
    for (int i = 1; i < 5; ++i) {
        acc += texture(u_tex, clamp(v_uv + step_uv * float(i), vec2(0.0), vec2(1.0))).rgb * W[i];
        acc += texture(u_tex, clamp(v_uv - step_uv * float(i), vec2(0.0), vec2(1.0))).rgb * W[i];
    }
    frag_color = vec4(acc, 1.0);
}
"#;

pub const COMPOSITE_FRAG: &str = r#"#version 330 core
in vec2 v_uv;
out vec4 frag_color;

uniform sampler2D u_color_tex;
uniform sampler2D u_ssao_tex;
uniform sampler2D u_normal_tex;
uniform sampler2D u_depth_tex;
uniform sampler2D u_bloom_tex;
uniform vec2 u_texel_size;
uniform int u_render_style;
uniform int u_ssao_enabled;
uniform int u_bloom_enabled;
uniform float u_exposure_ev;
uniform int u_tone_mapper;
uniform float u_crease_strength;
uniform int u_fxaa_enabled;

vec3 aces_filmic(vec3 rgb) {
    mat3 m_in = mat3(
        vec3(0.59719, 0.07600, 0.02840),
        vec3(0.35458, 0.90834, 0.13383),
        vec3(0.04823, 0.01566, 0.83777)
    );
    mat3 m_out = mat3(
        vec3(1.60475, -0.10208, -0.00327),
        vec3(-0.53108, 1.10813, -0.07276),
        vec3(-0.07367, -0.00605, 1.07602)
    );
    vec3 v = m_in * max(rgb, vec3(0.0));
    vec3 a = v * (v + vec3(0.0245786)) - vec3(0.0000905);
    vec3 b = v * (0.983729 * v + vec3(0.432951)) + vec3(0.238081);
    return clamp(m_out * (a / b), 0.0, 1.0);
}

vec3 agx_filmic(vec3 rgb) {
    const float MIN_EV = -12.47393;
    const float MAX_EV = 4.026069;
    mat3 m_in = mat3(
        vec3(0.842479, 0.0423282, 0.0423757),
        vec3(0.0784336, 0.878469, 0.0784336),
        vec3(0.0792237, 0.0791661, 0.879143)
    );
    mat3 m_out = mat3(
        vec3(1.19688, -0.0528969, -0.0529716),
        vec3(-0.0980209, 1.1519, -0.0980435),
        vec3(-0.0990297, -0.0989612, 1.15107)
    );
    vec3 val = max(m_in * max(rgb, vec3(0.0)), vec3(1e-10));
    vec3 x = clamp((log2(val) - MIN_EV) / (MAX_EV - MIN_EV), 0.0, 1.0);
    vec3 x2 = x * x;
    vec3 x4 = x2 * x2;
    vec3 curved = clamp(
        15.5 * x4 * x2 - 40.14 * x4 * x + 31.96 * x4 - 6.868 * x2 * x + 0.4298 * x2 + 0.1191 * x
            - vec3(0.00232),
        0.0,
        1.0
    );
    vec3 srgb_enc = clamp(m_out * curved, 0.0, 1.0);
    return pow(srgb_enc, vec3(2.2));
}

vec3 tone_map(vec3 hdr) {
    float gain = pow(2.0, clamp(u_exposure_ev, -4.0, 4.0)) * 1.38;
    vec3 lin = pow(max(hdr, vec3(0.0)), vec3(2.2)) * gain;
    vec3 mapped;
    if (u_tone_mapper == 1) {
        mapped = agx_filmic(lin);
    } else if (u_tone_mapper == 2) {
        mapped = lin / (vec3(1.0) + lin);
    } else {
        mapped = aces_filmic(lin);
    }
    return pow(clamp(mapped, 0.0, 1.0), vec3(1.0 / 2.2));
}

float luma_of(vec3 c) {
    return dot(c, vec3(0.299, 0.587, 0.114));
}

vec3 sample_scene_graded(vec2 uv) {
    vec3 col = texture(u_color_tex, uv).rgb;
    vec4 n_center = texture(u_normal_tex, uv);

    if (n_center.a > 0.5) {
        if (u_ssao_enabled != 0 && u_render_style != 3) {
            float ao = texture(u_ssao_tex, uv).r;
            float strength = (u_render_style == 1) ? 1.0 : (u_render_style == 2 ? 0.65 : 0.85);
            col *= mix(1.0, ao, strength);
        }

        if (n_center.a > 0.9) {
            float d_c = texture(u_depth_tex, uv).r;
            vec3 nc = n_center.xyz * 2.0 - 1.0;
            float norm_edge = 0.0;
            float depth_edge = 0.0;
            const vec2 OFF[4] = vec2[4](
                vec2( 1.0,  0.0),
                vec2(-1.0,  0.0),
                vec2( 0.0,  1.0),
                vec2( 0.0, -1.0)
            );
            for (int i = 0; i < 4; ++i) {
                vec2 suv = clamp(uv + OFF[i] * u_texel_size, vec2(0.0), vec2(1.0));
                vec4 n_s = texture(u_normal_tex, suv);
                float d_s = texture(u_depth_tex, suv).r;
                if (n_s.a > 0.5) {
                    vec3 ns = n_s.xyz * 2.0 - 1.0;
                    norm_edge = max(norm_edge, 1.0 - max(dot(nc, ns), 0.0));
                } else {
                    norm_edge = max(norm_edge, 0.8);
                }
                depth_edge = max(depth_edge, abs(d_s - d_c) / max(1.0 - d_c, 0.002));
            }
            float edge = clamp(
                smoothstep(0.22, 0.68, norm_edge) * 0.85 + smoothstep(0.035, 0.14, depth_edge),
                0.0,
                1.0
            );
            float ink_strength = (u_render_style == 2)
                ? 0.78
                : (u_render_style == 1 ? 0.38 : (u_render_style == 3 ? 0.0 : clamp(u_crease_strength, 0.0, 1.0)));
            vec3 ink_col = (u_render_style == 2) ? vec3(0.08, 0.18, 0.36) : vec3(0.14, 0.13, 0.12);
            col = mix(col, ink_col, edge * ink_strength);
        }
    }

    if (u_bloom_enabled != 0) {
        col += texture(u_bloom_tex, uv).rgb * 0.28;
    }
    return tone_map(col);
}

void main() {
    vec3 col_m = sample_scene_graded(v_uv);
    if (u_fxaa_enabled == 0) {
        frag_color = vec4(col_m, 1.0);
        return;
    }

    // Fast single-pass FXAA-style luma edge anti-aliasing over rooflines, mullions & creases
    vec3 col_nw = sample_scene_graded(clamp(v_uv + vec2(-1.0, -1.0) * u_texel_size, vec2(0.0), vec2(1.0)));
    vec3 col_ne = sample_scene_graded(clamp(v_uv + vec2( 1.0, -1.0) * u_texel_size, vec2(0.0), vec2(1.0)));
    vec3 col_sw = sample_scene_graded(clamp(v_uv + vec2(-1.0,  1.0) * u_texel_size, vec2(0.0), vec2(1.0)));
    vec3 col_se = sample_scene_graded(clamp(v_uv + vec2( 1.0,  1.0) * u_texel_size, vec2(0.0), vec2(1.0)));

    float lm = luma_of(col_m);
    float lnw = luma_of(col_nw);
    float lne = luma_of(col_ne);
    float lsw = luma_of(col_sw);
    float lse = luma_of(col_se);
    float lmin = min(lm, min(min(lnw, lne), min(lsw, lse)));
    float lmax = max(lm, max(max(lnw, lne), max(lsw, lse)));

    vec2 dir = vec2(-((lnw + lne) - (lsw + lse)), (lnw + lsw) - (lne + lse));
    float dir_reduce = max((lnw + lne + lsw + lse) * 0.25 * 0.125, 1.0 / 128.0);
    float rcp_min = 1.0 / (min(abs(dir.x), abs(dir.y)) + dir_reduce);
    dir = clamp(dir * rcp_min, vec2(-8.0), vec2(8.0)) * u_texel_size;

    vec3 rgb_a = 0.5 * (
        sample_scene_graded(clamp(v_uv + dir * (1.0 / 3.0 - 0.5), vec2(0.0), vec2(1.0)))
        + sample_scene_graded(clamp(v_uv + dir * (2.0 / 3.0 - 0.5), vec2(0.0), vec2(1.0)))
    );
    vec3 rgb_b = rgb_a * 0.5 + 0.25 * (
        sample_scene_graded(clamp(v_uv - dir * 0.5, vec2(0.0), vec2(1.0)))
        + sample_scene_graded(clamp(v_uv + dir * 0.5, vec2(0.0), vec2(1.0)))
    );
    float lb = luma_of(rgb_b);
    vec3 out_col = (lb < lmin || lb > lmax) ? rgb_a : rgb_b;
    frag_color = vec4(clamp(out_col, 0.0, 1.0), 1.0);
}
"#;
