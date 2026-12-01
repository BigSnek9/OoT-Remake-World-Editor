"""The game's models (Model/<project>.<model>.bfres.zs): shapes' positions, normals and triangles, for the viewer.

Switch BFRES version 10, as this game has it (offsets found from its files; field names after BfresLibrary):
  FRES header: +0x28 model array, +0xB0 buffer info {u32, u32 size, u64 offset}: where vertex and index data live
  FMDL: +0x20 vertex buffers (FVTX, 0x58 each), +0x28 shapes (FSHP, 0x60 each), +0x38 materials (FMAT, 0xB0 each),
        +0x68 u16 counts: vertex buffers, shapes, materials
  FMDL +0x18: the skeleton (FSKL): +0x04 u32 flags (& 0x7000: 0 quaternion, 0x1000 Euler XYZ rotations),
        +0x10 bones (0x58 each), +0x18 u16 matrix -> bone list, +0x38 u16 bones, smooth matrices, rigid matrices
  bone: +0x00 name, +0x22 i16 parent, +0x30 scale (3 f32), +0x3C rotation (4 f32), +0x4C translation (3 f32)
  FSHP +0x54 u16 bone, +0x5A u8 skin count: 0 = the shape moves with that bone (its vertices are in the bone's space);
        1 = each vertex with the bone _i0 picks (through the matrix list); 2+ = smooth skinning, already in model space
  FMAT: +0x08 name, +0x20 texture names (pointers to strings), +0x40 render-info values (pointers to strings; their
        names are hashed), +0xA3 u8 texture count; names are Tex/<name>.bntx.zs
        (the albedo one ends in _Alb; CmnTex_Bake* are shared light-bake maps)
        Render mode: the first of opaque / mask / translucent / custom among the render-info values (entry 11 of 31, or
        10 of 30; 1,279 of 1,279 materials in 400 sampled models have one). 4 entries after it: alpha test on ("true") or
        off ("false"); every "mask" material has it on (407 of 407 in 1,500 sampled models), most "opaque" ones off.
        16 entries after it: a "0"/"1" flag of unknown meaning ("1" on 613 opaque materials: hanging ivy, hedge leaves,
        window glass). alpha_rule() turns these into whether the viewer cuts holes where the texture's alpha is low.
  FVTX: +0x08 attributes (0x10 each: name, u32 format, u16 offset, u16 buffer), +0x30 buffer sizes (0x10 each),
        +0x38 strides (0x10 each), +0x48 u32 data offset, +0x4C u8 attributes, +0x4D u8 buffers, +0x50 u32 vertices
  FSHP: +0x08 name, +0x18 meshes (0x38 each, one per level of detail; packed shapes: their record, see oot.packed),
        +0x52 u16 material, +0x56 u16 vertex buffer,
        +0x5B u8 meshes
  mesh: +0x20 u32 index offset, +0x24 u32 primitive (3: triangles), +0x28 u32 index format (0 u8, 1 u16, 2 u32),
        +0x2C u32 index count, +0x30 u32 first vertex
Attribute formats: high byte the layout, low byte the type (1 unorm, 2 snorm, 3 uint, 4 sint, 5 float).

About 1 model in 8 stores its shapes packed (FSHP flag 0x10, no meshes, a blank FVTX): bit-packed meshlets for the
game's mesh shaders. read() decodes those with oot.packed.
"""
import re
import struct

import numpy as np

from . import packed


class Packed(ValueError):
    """a packed shape oot.packed could not decode"""

LAYOUT = {   # format >> 8: (components, bits each)
    0x02: (1, 8), 0x09: (2, 8), 0x0A: (1, 16), 0x0B: (4, 8), 0x0E: (4, 0), 0x0F: (1, 16), 0x12: (2, 16), 0x15: (4, 16),
    0x16: (1, 32), 0x17: (2, 32), 0x18: (3, 32), 0x19: (4, 32),
}


def _tangent4(d, at, fmt, count, stride):
    """count tangents as (x, y, z, w): w is the side the bitangent is on (+1 or -1; 10_10_10_2 keeps it in its top two bits, which _decode drops)"""
    out = _decode(d, at, fmt, count, stride)
    if fmt >> 8 == 0x0E:
        ws = [struct.unpack_from("<I", d, at + i * stride)[0] >> 30 for i in range(count)]
        return [(x, y, z, -1.0 if w >= 2 else 1.0) for (x, y, z), w in zip(out, ws)]
    return [(t[0], t[1], t[2], (-1.0 if t[3] < 0 else 1.0) if len(t) > 3 else 1.0) for t in out]


def _str(d, o):
    if not o: return ""
    n = struct.unpack_from("<H", d, o)[0]
    return d[o + 2: o + 2 + n].decode("utf-8", "replace")


def _decode(d, at, fmt, count, stride):
    """count values of an attribute, each as a tuple of floats"""
    layout, kind = fmt >> 8, fmt & 0xFF
    out = []
    if layout == 0x0E:   # 10_10_10_2
        for i in range(count):
            v = struct.unpack_from("<I", d, at + i * stride)[0]
            c = [(v >> s) & 0x3FF for s in (0, 10, 20)]
            if kind == 2: out.append(tuple(max(-1.0, (x - 1024 if x & 512 else x) / 511.0) for x in c))
            else: out.append(tuple(x / 1023.0 for x in c))
        return out
    n, bits = LAYOUT[layout]
    if bits == 16:
        code = {5: "e", 1: "H", 2: "h", 3: "H", 4: "h"}[kind]
        scale = {1: 65535.0, 2: 32767.0}.get(kind, 1.0)
    elif bits == 32:
        code, scale = {5: "f", 1: "I", 2: "i", 3: "I", 4: "i"}[kind], 1.0
    else:
        code = {1: "B", 2: "b", 3: "B", 4: "b"}[kind]
        scale = {1: 255.0, 2: 127.0}.get(kind, 1.0)
    st = struct.Struct("<" + code * n)
    for i in range(count):
        out.append(tuple(x / scale for x in st.unpack_from(d, at + i * stride)) if scale != 1.0
                   else st.unpack_from(d, at + i * stride))
    return out


# WHICH PICTURES THE GAME'S FILES REALLY HOLD (reported bugs, 2026-11-13: the Deku Tree and Dodongo's Cavern drawn with pictures missing). A material can name a colour
# picture that is in no file of the game (Mt_Rock_Deku_EdgeRockCaveWall_A: `Rock_Deku_EdgeRock_A_02_Alb`, in no folder) next to one that is
# (`Rock_Deku_CaveWall_A_Alb`): the first that EXISTS is its colour. With no colour picture at all but a glow (`_Emc`: the Deku Tree's sky light), it is the
# glow, added. The server sets HAVE (name -> bool); None: every name counts (the tests, the tools).
HAVE = None


def _have(n):
    return HAVE is None or bool(HAVE(n))


def albedo(names, material=""):
    """which of a material's textures is its colour: the _Alb one (some have a suffix: _Alb.00). Terrain materials
    (Mt_TerraMaterial_<n>, textures MaterialAlb + MaterialCmb): "MaterialAlb#<n>", layer n of that 90-layer array.
    Otherwise "@terrain" for another terrain blend, "@water" for water (normal and flow maps only), "@watervol" for a
    water volume (Mt_WaterVolume*: no textures, a box whose top is the water surface; the viewer does not draw it), "" for
    none.
    Eyes, made of layers the game blends in its shader (the viewer draws each as its render info says):
    "@eye:<iris>:<sclera>:<mask>" an eyeball (iris and sclera pictures, the mask's red picks the iris);
    "@add:<emc>" an eye's outer shell (no colour, a highlight added one + one; read() adds ":<strength>", the
    material's ns_emission_intensity, and for an eye ":<size>:<turn>", `highlight_place`); "@shade:<alb>" an eye shadow
    (a translucent layer whose red is how dark)."""
    alb = [n for n in names if re.search(r"_Alb(\.\d+)?$", n)]
    sclera = next((n for n in alb if "Eye_Inner_Sclera" in n), None)
    mask = next((n for n in names if "Eye_Inner_Mask" in n), None)
    iris = next((n for n in alb if n != sclera), None)
    if sclera and mask and iris: return f"@eye:{iris}:{sclera}:{mask}"
    emc = next((n for n in names if re.search(r"_Emc(\.\d+)?$", n)), None)
    if "Eye_Outer" in material and emc and not alb: return f"@add:{emc}"
    if re.search(r"eye_?shadow", material, re.I):
        # (young Malon's names a one-channel `_Gn3` picture, all 0: no shadow at all. Not read, it was drawn as an opaque grey shell over her eyes, white eyes in
        # the editor, seen 2026-11-18. The same layer either way: its red is how dark, so an empty one shows nothing)
        shade = alb if alb else [n for n in names if re.search(r"_Gn\d(\.\d+)?$", n)]
        if len(shade) == 1: return f"@shade:{shade[0]}"
    for n in names:
        if re.search(r"_Alb(\.\d+)?$", n) and n != "MaterialAlb" and _have(n): return n
    if alb and emc and _have(emc) and "MaterialAlb" not in names: return f"@add:{emc}"      # (no colour picture in the files, but a glow)
    if alb and HAVE is not None and "MaterialAlb" not in names and "MaterialCmb" not in names: return "@missing:" + alb[0]      # (it names colour pictures and the files hold none: the server finds a stand-in)
    if "MaterialAlb" in names or "MaterialCmb" in names:
        m = re.search(r"TerraMaterial_(\d+)$", material)
        return f"MaterialAlb#{int(m.group(1))}" if m else "@terrain"
    # (water: normal and flow pictures only, by any of the names the game gives them. "WaterFall" was not among them: Zora's River's great
    # waterfall, `CmnTex_Map_WaterFall_Big_1_Nrm` + `…_Gn3`, was drawn plain grey (a reported bug, 2026-11-14))
    if not alb and any(n.startswith("Water") or "Flowmap" in n or n.endswith("_Fx") or "WaterFall" in n for n in names): return "@water"      # (never a material that names a colour picture, even one the files lack: the Deku Tree's vines carry a wind-noise _Fx)
    if not names and "WaterVolume" in material: return "@watervol"
    return ""


# Shader parameters and options are named by a 64-bit hash; the game's own table of names is
# Shader/ExternalBinaryString.bfres.zs (its sorted hash array, entry i named by entry i + 1 of its dictionary).
TEX_MTX = (0x5e0f8e359deb7624, 0x50c1cd846e0ac918)   # ns_tex_mtx0, ns_tex_mtx1: the texture matrices of texcoord 0, 1
TEXCOORD0_MAPPING = 0xc4607fe9facbea0d   # ns_texcoord0_mapping: where texcoord 0 comes from (absent: the mesh's UVs)


# A MIXED COLOUR (a reported bug, 2026-11-14, Desert Colossus drawn with pictures missing: its statue's face and chest and its cliffs were white).
# Most materials take their colour from their first colour picture. A material with `ns_enable_expression_evaluate` on and
# `ns_albedo_select` 200 does not: its colour is worked out from several pictures by a formula (`ns_expression_evaluate_graph`,
# not decoded). The Colossus's face names its own picture first, Statue_DesertColossus_Face_A_Alb, which is pale grey: the carving's
# light and dark, no colour; the colour is in the tiling pictures after it (the valley's rock and soil), laid over the piece many
# times (the scales in ns_tex_mtx1 … 5). `mixed(d, m, names)` → (the colour pictures it names that the files hold, in order; the
# largest of those scales), or None for a plain material. Whether the first one is a grey carving the server decides from the
# picture itself (server.py `model_shapes`).
EXPRESSION, ALBEDO_SELECT = 0x9258f0cad2e40ea5, 0x904ffcdcae9e4a32      # ns_enable_expression_evaluate, ns_albedo_select
TEX_MTX_MORE = (0x50c1cd846e0ac918, 0x90b8a4f549d4833d, 0x6c1ce8c59b7933be, 0xb143969841e63e3c, 0x1acfdd0d3cd77935)      # ns_tex_mtx1 … 5


# AN EYE'S OWN LOOK (a reported bug, 2026-11-14: the eyes of many models did not look as in the game; a design decision: the game's own
# shaders are the reference). Every character's eyeball names the SAME pictures (a blue iris, a pale sclera, a mask whose red is a disc, a depth picture and two normal
# maps); what differs per character is in the material's parameters. HOW THE GAME USES THEM IS READ FROM ITS OWN SHADER, not inferred: the eyeball's
# fragment program (shader archive model "model", program 1125 for Npc_Kokiri_WC_001's Mt_Eye_Inner; in the runner's cache as key c295568040df4caa),
# written out as text by experiments/shaders (README there). With uv the eyeball's own coordinates and p = uv - 0.5:
#     mask   = Mask(p * scalar3 + 0.5).r                                 (the depth picture and the iris's normal map are read at the same place)
#     iris   = Iris(p * (scalar2 + scalar3) + 0.5 + a shift that grows with the viewing angle: the cornea's refraction, none seen straight on)
#     h,s,v  = HSV(iris);   h = clamp(h + 2 * color2.x - 1);   s = clamp(s + 2 * color2.y - 1);   v = clamp(v + 2 * color2.z - 1)      (clamped 0..1, not wrapped)
#     white  = clamp(Sclera(uv) * 2 * color2.w)
#     colour = mix(white, RGB(h,s,v), mask)                              all in linear light (the colour pictures are sRGB ones)
#   ns_param_scalar3   the size of the iris's disc: 1.8 on young Zelda, 1.03 on Sheik, 0.55 on a Goron, 0 on two models (then the mask is read at its middle: all iris)
#   ns_param_scalar2   added to it for the iris PICTURE: 0.8 + 1.2 on a Kokiri girl, so her iris picture is drawn at half size and its whole pattern shows
#   ns_param_color2    the colour shift, 0.5 = none, ADDED and doubled: Sheik's 0.89 and Impa's 0.97 run the blue (0.59 of a turn) past the end, where it is held at red;
#                      young Zelda's 0.40 lands on green; the fourth number scales the white
# Still in that program and not drawn here: the shift with the viewing angle (ns_param_scalar1 times the depth picture), the eye's own glow (its colour times
# ns_param_color1 times a factor of ns_param_scalar5 / 6 / 7), and all of its lighting.
EYE_IRIS_SCALE, EYE_IRIS_SHIFT, EYE_IRIS_PICTURE = 0x3851331d68fbd697, 0x187464ec6541f6e, 0xb61b3b19f9efd69f      # ns_param_scalar3, ns_param_color2, ns_param_scalar2
EMISSION = 0xf686dfdef5207cb8      # ns_emission_intensity: how strong a glow picture is added (an eye's highlight: 0.5 or 0.6 on most, 0.8 on young Malon)


def _eye_text(scale, shift, picture):
    return "%g:%s:%g" % (round(scale, 3), ",".join("%g" % round(v, 3) for v in shift), round(picture, 3))


def eye_name(tex, scale=None, shift=None, picture=None):
    """the "@eye:<iris>:<sclera>:<mask>:<scalar3>:<h>,<s>,<v>,<w>:<scalar2>" name with other numbers (a kind's own: oot/variant.py reads them from its variation clip)"""
    parts = tex.split(":")
    if len(parts) != 7 or parts[0] != "@eye": return tex
    if scale is not None and abs(scale) < 100: parts[4] = "%g" % round(scale, 3)
    if shift is not None and len(shift) in (3, 4) and all(abs(v) < 100 for v in shift):
        old = parts[5].split(",")
        parts[5] = ",".join(["%g" % round(v, 3) for v in shift] + old[len(shift):])
    if picture is not None and abs(picture) < 100: parts[6] = "%g" % round(picture, 3)
    return ":".join(parts)


# THE EYE'S HIGHLIGHT (the outer shell, Mt_Eye_Outer: its own program, read the same way). Its picture is read at
#     rotate(scalar3 turns) * ((mix(uv, 0.5 + 0.5 * the shell's normal as the camera sees it, scalar2) - 0.5) * scalar0) + 0.5
# and added at ns_emission_intensity. So scalar0 is how much of the picture spans the eye (0.6 on a Kokiri girl: the glints 1.67 times bigger), scalar3 turns it,
# and scalar2 (0.3 on most) slides the glints with the viewing angle. The slide is not drawn here; the size and the turn are.
HIGHLIGHT_SIZE, HIGHLIGHT_TURN = 0x5562b90784066738, 0x3851331d68fbd697      # ns_param_scalar0, ns_param_scalar3


def highlight_place(d, m):
    """(ns_param_scalar0, ns_param_scalar3) of an eye's outer shell: see above. Without them: 1, 0."""
    ps = {h: off for h, typ, off in material_params(d, m)}
    out = []
    for h, default in ((HIGHLIGHT_SIZE, 1.0), (HIGHLIGHT_TURN, 0.0)):
        try: v = struct.unpack_from("<f", d, ps[h])[0] if h in ps else default
        except struct.error: v = default
        out.append(v if v == v and abs(v) < 100 else default)
    return tuple(out)


def emission(d, m):
    """a material's glow strength (ns_emission_intensity), 1.0 when it has none or a senseless one"""
    off = next((off for h, typ, off in material_params(d, m) if h == EMISSION), None)
    try: v = struct.unpack_from("<f", d, off)[0] if off is not None else 1.0
    except struct.error: v = 1.0
    return v if 0.0 <= v <= 16.0 else 1.0


def eye_look(d, m):
    """(ns_param_scalar3, ns_param_color2's four numbers, ns_param_scalar2) of an eyeball material, as the file has them: see above.
    A material without one of them: 1, (0.5, 0.5, 0.5, 0.5) (no shift), 0."""
    ps = {h: off for h, typ, off in material_params(d, m)}
    scale, shift, picture = 1.0, (0.5, 0.5, 0.5, 0.5), 0.0
    try:
        if EYE_IRIS_SCALE in ps: scale = struct.unpack_from("<f", d, ps[EYE_IRIS_SCALE])[0]
        if EYE_IRIS_SHIFT in ps: shift = struct.unpack_from("<4f", d, ps[EYE_IRIS_SHIFT])
        if EYE_IRIS_PICTURE in ps: picture = struct.unpack_from("<f", d, ps[EYE_IRIS_PICTURE])[0]
    except struct.error:
        pass
    ok = lambda v: v == v and abs(v) < 100      # (a number, and not a wild one: the bytes of something else)
    if not ok(scale): scale = 1.0
    if not all(ok(v) for v in shift): shift = (0.5, 0.5, 0.5, 0.5)
    if not ok(picture): picture = 0.0
    return scale, tuple(shift), picture


# ONE GRAPH READ FROM THE GAME'S OWN SHADER (a reported bug, 2026-11-18: the Spirit Temple's Wall Deco C 01 drawn off-white, and every other material
# of the same graph with it). `ns_expression_evaluate_graph` 3105506511 (191 materials: carved trims,
# temple blocks under a detail map, the Colossus's altar and rocks) is, in its program (experiments/shaders, program 16065 for the Wall Deco):
#     colour = clamp(first picture * mix(1, picture[scalar6], clamp(scalar0)))
# scalar6 names the LAST colour picture after the first in all 191 (3 with two of them, 6 with three), scalar0 is how much (0.5 on most; 0.9 on the Wall
# Deco, whose own picture is a pale carving and whose colour is the temple's sandstone). The graph's other 33 siblings read in the same way are blends of
# one picture into another by a mask (moss, dirt, sand over the base) or a tint: their first picture is their base, and they are left as they were.
GRAPH, MULTIPLY_GRAPH = 0x0d8a1bd2bf2c9d42, "3105506511"      # ns_expression_evaluate_graph, the one that multiplies
SCALAR0 = 0x5562b90784066738      # ns_param_scalar0


def mixed(d, m, names):
    """(the colour pictures it names that the files hold, in order; the largest tiling scale; how much the last one multiplies the first, 0..1, for the
    multiplying graph (see above), else None), or None for a plain material"""
    albs = [n for n in names if re.search(r"_Alb(\.\d+)?$", n) and n != "MaterialAlb" and _have(n)]
    if len(albs) < 2: return None
    o = shader_options(d, m)
    if o.get(EXPRESSION) != "1" or o.get(ALBEDO_SELECT) != "200": return None
    scale, amount = 1.0, None
    for h, typ, off in material_params(d, m):
        if typ == 30 and h in TEX_MTX_MORE:
            try: su, sv = struct.unpack_from("<2f", d, off + 4)
            except struct.error: continue
            if su == su and sv == sv: scale = max(scale, abs(su), abs(sv))
        elif h == SCALAR0 and o.get(GRAPH) == MULTIPLY_GRAPH:
            try: v = struct.unpack_from("<f", d, off)[0]
            except struct.error: continue
            if v == v: amount = max(0.0, min(1.0, v))
    if o.get(GRAPH) == MULTIPLY_GRAPH and amount is None: amount = 1.0      # (no scalar0 in its list: the shader's own default, 1)
    return albs, scale, amount


# A GROUND THAT BLENDS IN A TERRAIN LAYER (a reported bug, 2026-11-18, at Hyrule Castle's garden: grass missing in places). `ns_expression_evaluate_graph`
# 1308668942 (176 materials outside the terrain: the castle's garden ground, Kakariko's blocks, the Fire Temple's floor tiles, Death Mountain's cliffs, the
# field's hiding-hole joints) names its own colour picture and the game's 90-layer terrain array (MaterialAlb). Its program (experiments/shaders, 23202 for
# Mt_Land_HyruleCastle_Courtyard_Ground_A_01) is, with c the vertex colour's red (_c0: the vertex shader passes it on as is):
#     x = (c - 0.5) * scalar3 + (own picture's height (RAH blue) - 0.5) * scalar2 + scalar0      (+ a scene number taken as 1, its neutral)
#     w = clamp((layer[texture3_array_index].alpha - x) / clamp(scalar1, 0.01, 1), 0, 1)
#     colour = mix(own picture * color0, layer[texture0_array_index] * color1, w)
# The own picture is read at ns_tex_mtx1 of the UVs, the layer at ns_tex_mtx0 (both 1 on 165 of the 176). The editor drew the own picture alone: gravel
# where the game has grass. `terra_blend(d, m, names)` → {layer, height_layer, s0..s3, k0, k1 (the two UV scales), tint (color1 as rrggbb, or "")}, or None.
TERRA_BLEND_GRAPH = "1308668942"
TERRA_IDX0, TERRA_IDX3 = 0xcb1fab417509a902, 0x0ce37d187843ec7e      # ns_param_texture0_array_index, ns_param_texture3_array_index
TERRA_SCALARS = (0x5562b90784066738, 0xc8fe5105f75ad71f, 0xb61b3b19f9efd69f, 0x3851331d68fbd697)      # ns_param_scalar0 … 3
COLOR1 = 0xe647277d46e8c1d8      # ns_param_color1
COLOR0 = 0x68e131e72bcd91ad      # ns_param_color0
TEX0_SAMPLER, TEX3_SAMPLER = 0x2ffff7bb126dbf42, 0x18f292af20935200      # ns_texture0_sampler, ns_texture3_sampler: "100", the terrain array


# TWO TERRAIN LAYERS (a reported bug, 2026-11-18, the castle's lower garden: the ground drawn as a flat colour). Graph 176268057 (Mt_TerraMaterial_<a>_Blend_<b>,
# Mt_Land_Hrlcastle_Ground_River_A_01, …) names no picture of its own: both are layers of MaterialAlb, and the editor drew the "@terrain" flat colour. Its program
# (experiments/shaders, Land_HrlCastle_HyruleCastle_B Mt_TerraMaterial_008_Blend_026) is TERRA_BLEND's with the own picture a layer too: own colour
# layer[texture4_array_index], own height layer[texture7_array_index].alpha (in place of the RAH blue), both at the same UVs (the vertex shader reads _u0 for both).
# `terra_blend` gives them as "own" and "own_height"; read() names the shape's colour "MaterialAlb#<own>".
TERRA_PAIR_GRAPH = "176268057"
TERRA_IDX4, TERRA_IDX7 = 0x2259184b33cf6937, 0xd809cad3cce4b3cf      # ns_param_texture4_array_index, ns_param_texture7_array_index
TEX4_SAMPLER = 0xd1204fcd5968ba0e      # ns_texture4_sampler


def terra_blend(d, m, names):
    if "MaterialAlb" not in names: return None
    o = shader_options(d, m)
    if o.get(GRAPH) not in (TERRA_BLEND_GRAPH, TERRA_PAIR_GRAPH) or o.get(TEX0_SAMPLER) != "100" or o.get(TEX3_SAMPLER) != "100": return None
    pair = o.get(GRAPH) == TERRA_PAIR_GRAPH
    if pair and o.get(TEX4_SAMPLER) != "100": return None
    ps = {h: off for h, typ, off in material_params(d, m)}
    try:
        idx0, idx3 = (struct.unpack_from("<i", d, ps[h])[0] for h in (TERRA_IDX0, TERRA_IDX3))
        own = tuple(struct.unpack_from("<i", d, ps[h])[0] for h in (TERRA_IDX4, TERRA_IDX7)) if pair else None
        s = [struct.unpack_from("<f", d, ps[h])[0] for h in TERRA_SCALARS]
        tint = struct.unpack_from("<3f", d, ps[COLOR1]) if COLOR1 in ps else (1.0, 1.0, 1.0)
        own_tint = struct.unpack_from("<3f", d, ps[COLOR0]) if pair and COLOR0 in ps else (1.0, 1.0, 1.0)
    except (KeyError, struct.error):
        return None
    if not all(0 <= i < 256 for i in (idx0, idx3) + (own or ())) or not all(v == v and abs(v) < 100 for v in s): return None
    m0, m1 = texture_matrices(d, m)
    k = [abs(x[1]) if x and x[1] == x[1] and 0.01 < abs(x[1]) < 64 else 1.0 for x in (m0, m1)]
    hexed = lambda c: "" if all(abs(v - 1) < 0.01 for v in c) else "%02x%02x%02x" % tuple(max(0, min(255, round(v * 255))) for v in c)
    out = {"layer": idx0, "height_layer": idx3, "s0": s[0], "s1": s[1], "s2": s[2], "s3": s[3], "k0": k[0], "k1": k[1], "tint": hexed(tint)}
    if own: out.update(own=own[0], own_height=own[1], own_tint=hexed(own_tint))
    return out


def shader_options(d, m):
    """a material's (at m) shader options: {name hash: value}, booleans as "1" / "0", choices as their text. Its
    shader info holds the booleans (bits), the choices (text), and per value the index of its name in the shader
    assign's option dictionary (names stored as hashes)."""
    q = lambda o: struct.unpack_from("<Q", d, o)[0]

    def text(p):
        if not p or p + 2 >= len(d): return None
        n = struct.unpack_from("<H", d, p)[0]
        if n > 64 or p + 2 + n >= len(d) or d[p + 2 + n] != 0: return None
        return d[p + 2:p + 2 + n].decode("latin1")
    try:
        si = q(m + 0x10)
        a = q(q(si) + 0x40)
        if not a: return {}
        n = struct.unpack_from("<I", d, a + 4)[0]
        names = [q(a + 8 + 16 * i + 8) for i in range(1, n + 1)]
        n_bool = struct.unpack_from("<H", d, si + 0x46)[0]
        bits = q(q(si + 0x28)) if q(si + 0x28) else 0
        values, sp = [], q(si + 0x30)
        while sp and len(values) < n:
            v = text(q(sp + 8 * len(values)))
            if v is None: break
            values.append(v)
        total, ip = n_bool + len(values), q(si + 0x38)
        idx = struct.unpack_from("<%dh" % total, d, ip) if ip else range(total)
        out = {}
        for i in range(n_bool):
            if 0 <= idx[i] < n: out[names[idx[i]]] = "1" if bits >> i & 1 else "0"
        for j, v in enumerate(values):
            if 0 <= idx[n_bool + j] < n: out[names[idx[n_bool + j]]] = v
        return out
    except (struct.error, IndexError):
        return {}


def texture_matrices(d, m):
    """a material's (at m) ns_tex_mtx0 and ns_tex_mtx1, each (mode, scale u, scale v, rotation, translate u, translate v)
    or None. A parameter is (8 bytes, name hash u64, data offset u16, type u16) in the shader assign's list; type 30 is
    a texture matrix, 24 bytes at the material's parameter data + offset."""
    q = lambda o: struct.unpack_from("<Q", d, o)[0]
    try:
        sa = q(q(m + 0x10))
        pa, n, data = q(sa + 0x20), struct.unpack_from("<H", d, sa + 0x4A)[0], q(m + 0x58)
        out = {}
        for i in range(n):
            e = pa + i * 0x18
            off, typ = struct.unpack_from("<HH", d, e + 0x10)
            if typ == 30 and q(e + 8) in TEX_MTX: out[q(e + 8)] = struct.unpack_from("<I5f", d, data + off)
        return [out.get(h) for h in TEX_MTX]
    except (struct.error, IndexError):
        return [None, None]


def water_marker(d, m):
    """a water material: "@water:<su0>,<sv0>:<su1>,<sv1>" when its texcoord 0 is not the mesh's UVs but a projection
    (ns_texcoord0_mapping "100": every water plane, with or without UVs; the waterfalls use their UVs), with the scales
    of its two texture matrices (0.1 and 0.05 on the planes); else "@water". The projection itself is in the game's
    compiled shader, not readable: the viewer takes it as world x / z in metres (an inference)."""
    if shader_options(d, m).get(TEXCOORD0_MAPPING) != "100": return "@water"
    m0, m1 = texture_matrices(d, m)
    if not m0 or not m1 or m0[0] or m1[0]: return "@water"
    return "@water:%g,%g:%g,%g" % (m0[1], m0[2], m1[1], m1[2])


# THE POISON BOG (a reported bug, 2026-11-23: Obj_WaterPlaneDirty_A_06 in the graveyard drawn red; in the game it is a sickly green, a poison type of
# water). `ns_expression_evaluate_graph` 3165886744 (Mt_PoisonBog: the five poison bog planes, Land_HrlCityAdult_PoisonBog_A_01; o_water_type 1), read from
# its program (shader archive program 1674, the runner's cache key 0a86afbc32277dfa; experiments/shaders/README.md "The poison bog"). Its four pictures
# in the material's order: 0 a 1 x 43 hue ramp (_Alb), 1 the common ripple normal map (_Nrm), 2 a one-channel noise (_Emm), 3 an offset picture (_Ind);
# all four repeat (the material's samplers). Texcoord k is ns_tex_mtx<k> applied to the world's x, z (ns_texcoord<k>_mapping "100", the vertex program):
#     N      = clamp(Nrm(uv0).xy + Nrm(uv1).xy) * 2 - 2, -1, 1)            the ripples (also the lighting's normal)
#     n      = Emm(uv2 + (Ind(uv3).xy + N) * scalar6).r                     the bog's noise
#     base   = mix(0.005, color3.rgb, n * depthF * color3.w)
#     albedo = mix(base, ramp(0, 1.5 + 3 n) * color0.rgb, clamp(2.5 n - 0.5) * color0.w)      (the ramp wraps: an oily rainbow on the noise's peaks)
#     w      = depthF * (0.2 + 0.8 n) * color2.w
#     emission = mix(behind * color1.rgb, color2.rgb / exp2(env[908]), w) * vertex red ^ 2 * ns_emission_intensity
#     (behind: the picture already drawn, read at the screen point moved by N * scalar0 / depth, that move faded out where what is behind is nearer than
#     1 / scalar1; depthF = 1 - (1 - clamp(how deep the bog is there / scalar7)) ^ 4, from the scene's depth)
# The rest of the program lights `albedo` with roughness scalar5 and a reflectance of 0.02, and adds the emission.
POISON_GRAPH = "3165886744"
POISON_MAPPING = (TEXCOORD0_MAPPING, 0xd8599bb5e33e099e, 0x23cc62b3fe0ea494, 0x55992f22c9453ab8)      # ns_texcoord0..3_mapping
POISON_MTX = (0x5e0f8e359deb7624, 0x50c1cd846e0ac918, 0x90b8a4f549d4833d, 0x6c1ce8c59b7933be)      # ns_tex_mtx0..3
POISON_NUM = {"s0": 0x5562b90784066738, "s1": 0xc8fe5105f75ad71f, "s5": 0xa2be69e1fe91cba0, "s6": 0xec7ba6d07597f339, "s7": 0x60442a570f8c92cd,
              "c0": 0x68e131e72bcd91ad, "c1": 0xe647277d46e8c1d8, "c2": 0x0187464ec6541f6e, "c3": 0x961383b79667f911, "e": EMISSION}      # ns_param_scalar0/1/5/6/7, ns_param_color0..3, ns_emission_intensity


def poison_marker(d, m, names):
    """a poison bog material (POISON_GRAPH, every texcoord projected): "@poison:<alb>:<nrm>:<emm>:<ind>:<su,sv,rot,tu,tv x 4, by ;>:<scalar0,scalar1,
    scalar5,scalar6,scalar7>:<color0 r,g,b,a>:<color1 r,g,b>:<color2 r,g,b,a>:<color3 r,g,b,a>:<ns_emission_intensity>", or None (the Shadow Temple's poison waterfall,
    the same graph on its own UVs, is not one)"""
    if len(names) < 4: return None
    o = shader_options(d, m)
    if o.get(GRAPH) != POISON_GRAPH or any(o.get(h) != "100" for h in POISON_MAPPING): return None
    ps = {h: off for h, typ, off in material_params(d, m)}
    try:
        mtx = [struct.unpack_from("<I5f", d, ps[h]) for h in POISON_MTX]
        if any(x[0] for x in mtx): return None      # (mode 0, the Maya matrix, on all four: the only one the editor's formula is)
        num = {k: struct.unpack_from("<4f" if k[0] == "c" else "<f", d, ps[h]) for k, h in POISON_NUM.items() if h in ps}
    except (KeyError, struct.error):
        return None
    if any(k not in num for k in ("c0", "c1", "c2", "c3", "s6")): return None
    g = lambda vs: ",".join("%g" % round(v, 5) for v in vs)
    sc = (num.get("s0", (0.0,))[0], num.get("s1", (1.0,))[0], num.get("s5", (0.5,))[0], num["s6"][0], num.get("s7", (1.0,))[0])
    return "@poison:" + ":".join(list(names[:4]) + [";".join(g(x[1:]) for x in mtx), g(sc), g(num["c0"]), g(num["c1"][:3]), g(num["c2"]), g(num["c3"]),
                                                    "%g" % round(num.get("e", (1.0,))[0], 5)])


def _rot(r, euler):
    if euler:   # (X first, then Y, then Z)
        cx, cy, cz, sx, sy, sz = *np.cos(r[:3]), *np.sin(r[:3])
        rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
        ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
        rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
        return rz @ ry @ rx
    x, y, z, w = r
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def skeleton(d, mdl):
    """(each bone's matrix in model space (4x4), the matrix -> bone list); ([], []) without a skeleton"""
    q = lambda o: struct.unpack_from("<Q", d, o)[0]
    sk = q(mdl + 0x18)
    if not sk or d[sk: sk + 4] != b"FSKL": return [], []
    euler = (struct.unpack_from("<I", d, sk + 4)[0] & 0x7000) == 0x1000
    n_bones, n_smooth, n_rigid = struct.unpack_from("<HHH", d, sk + 0x38)
    bones, world = q(sk + 0x10), []
    for b in range(n_bones):
        bo = bones + b * 0x58
        parent, = struct.unpack_from("<h", d, bo + 0x22)
        scale = np.array(struct.unpack_from("<3f", d, bo + 0x30))
        rot = np.array(struct.unpack_from("<4f", d, bo + 0x3C))
        local = np.eye(4)
        local[:3, :3] = _rot(rot, euler) * scale
        local[:3, 3] = struct.unpack_from("<3f", d, bo + 0x4C)
        world.append(world[parent] @ local if 0 <= parent < b else local)
    m2b = list(struct.unpack_from("<%dH" % (n_smooth + n_rigid), d, q(sk + 0x18))) if q(sk + 0x18) else []
    return world, m2b


def _quat(m):
    """a rotation matrix's unit quaternion (x, y, z, w)"""
    t = m[0, 0] + m[1, 1] + m[2, 2]
    if t > 0:
        k = 0.5 / np.sqrt(t + 1.0)
        q = [(m[2, 1] - m[1, 2]) * k, (m[0, 2] - m[2, 0]) * k, (m[1, 0] - m[0, 1]) * k, 0.25 / k]
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        k = 2.0 * np.sqrt(1.0 + m[0, 0] - m[1, 1] - m[2, 2])
        q = [0.25 * k, (m[0, 1] + m[1, 0]) / k, (m[0, 2] + m[2, 0]) / k, (m[2, 1] - m[1, 2]) / k]
    elif m[1, 1] > m[2, 2]:
        k = 2.0 * np.sqrt(1.0 + m[1, 1] - m[0, 0] - m[2, 2])
        q = [(m[0, 1] + m[1, 0]) / k, 0.25 * k, (m[1, 2] + m[2, 1]) / k, (m[0, 2] - m[2, 0]) / k]
    else:
        k = 2.0 * np.sqrt(1.0 + m[2, 2] - m[0, 0] - m[1, 1])
        q = [(m[0, 2] + m[2, 0]) / k, (m[1, 2] + m[2, 1]) / k, 0.25 * k, (m[1, 0] - m[0, 1]) / k]
    q = np.array(q, dtype=np.float64)
    return q / max(np.linalg.norm(q), 1e-12)


def bones(d):
    """The first model's skeleton for animating it: [{"n": name, "p": parent (-1: root), "t": translation,
    "r": rotation quaternion (x, y, z, w), "s": scale}], each local to its parent, in the skeleton's own order (the
    order skin indices refer to). Euler skeletons are converted. [] without a skeleton."""
    q = lambda o: struct.unpack_from("<Q", d, o)[0]
    mdl = q(0x28)
    sk = q(mdl + 0x18)
    if not sk or d[sk: sk + 4] != b"FSKL": return []
    euler = (struct.unpack_from("<I", d, sk + 4)[0] & 0x7000) == 0x1000
    n_bones = struct.unpack_from("<H", d, sk + 0x38)[0]
    out, at = [], q(sk + 0x10)
    for b in range(n_bones):
        bo = at + b * 0x58
        parent, = struct.unpack_from("<h", d, bo + 0x22)
        rot = np.array(struct.unpack_from("<4f", d, bo + 0x3C))
        quat = _quat(_rot(rot, True)) if euler else rot / max(np.linalg.norm(rot), 1e-12)
        out.append({"n": _str(d, q(bo)), "p": parent if 0 <= parent < b else -1,
                    "t": [round(float(v), 6) for v in struct.unpack_from("<3f", d, bo + 0x4C)],
                    "r": [round(float(v), 7) for v in quat],
                    "s": [round(float(v), 6) for v in struct.unpack_from("<3f", d, bo + 0x30)]})
    return out


def _skin(skin, bone, get, vb, matrix_bone, n_bones, nv, most=4):
    """(uint16 [nv, most] bone indices, uint8 [nv, most] weights summing to 255) for one shape's vertices, or None when it
    cannot be read. skin: the shape's skin count (0: all on its bone; 1: rigid, the bone _i0 picks; 2+: smooth).
    most: how many influences a vertex keeps, its largest (4: the level's; 8: all the file has, _i0 _i1 / _w0 _w1. A face is on up to 8
    bones: of Nabooru's 2,091 face vertices 611 lose weight at 4, up to 36% of it, and her face came out in facets as it moved)."""
    if skin == 0:
        if bone >= n_bones: return None
        ix = np.zeros((nv, most), np.uint16); ix[:, 0] = bone
        wt = np.zeros((nv, most), np.uint8); wt[:, 0] = 255
        return ix, wt
    if "_i0" not in vb or not matrix_bone: return None
    m2b = np.array(matrix_bone, dtype=np.int64)
    idx = [np.array(get("_i0"), dtype=np.int64).reshape(nv, -1)]
    if skin == 1:
        b = m2b[np.minimum(idx[0][:, 0], len(m2b) - 1)]
        ix = np.zeros((nv, most), np.uint16); ix[:, 0] = np.where(b < n_bones, b, 0)
        wt = np.zeros((nv, most), np.uint8); wt[:, 0] = 255
        return ix, wt
    if "_w0" not in vb: return None
    wts = [np.array(get("_w0"), dtype=np.float64).reshape(nv, -1)]
    if "_i1" in vb and "_w1" in vb:
        idx.append(np.array(get("_i1"), dtype=np.int64).reshape(nv, -1))
        wts.append(np.array(get("_w1"), dtype=np.float64).reshape(nv, -1))
    I = np.concatenate([a[:, :min(a.shape[1], w.shape[1])] for a, w in zip(idx, wts)], axis=1)[:, :skin]
    W = np.concatenate([w[:, :min(a.shape[1], w.shape[1])] for a, w in zip(idx, wts)], axis=1)[:, :skin]
    order = np.argsort(-W, axis=1)[:, :most]
    I, W = np.take_along_axis(I, order, 1), np.take_along_axis(W, order, 1)
    if I.shape[1] < most:
        I = np.pad(I, ((0, 0), (0, most - I.shape[1]))); W = np.pad(W, ((0, 0), (0, most - W.shape[1])))
    B = m2b[np.minimum(I, len(m2b) - 1)]
    W = np.where(B < n_bones, W, 0.0)
    tot = W.sum(axis=1, keepdims=True)
    W = np.where(tot > 0, W / np.maximum(tot, 1e-12), np.array([[1.0] + [0.0] * (most - 1)]))
    q8 = np.floor(W * 255 + 0.5).astype(np.int64)
    q8[:, 0] += 255 - q8.sum(axis=1)   # (exactly 255 each: the largest takes the rounding)
    return np.where(B < n_bones, B, 0).astype(np.uint16), np.clip(q8, 0, 255).astype(np.uint8)


def normal_map(names, colour=""):
    names = [n for n in names if _have(n)]      # (as the colour: only a picture the files hold)
    """a material's normal map: the one named like its colour texture (_Alb -> _Nrm), else its first _Nrm"""
    if colour.endswith("_Alb") and colour[:-4] + "_Nrm" in names: return colour[:-4] + "_Nrm"
    return next((n for n in names if re.search(r"_Nrm(\.\d+)?$", n) and not n.startswith("CmnTex_Bake")), "")


MODES = ("opaque", "mask", "translucent", "custom")

# PARTS THE GAME DOES NOT PUT IN ITS PICTURE (a design decision, 2026-11-14).
# A material's render info says which of the game's passes draw it. Its names are hashed like the shader parameters (hash_names): the shader
# assign lists (hash, type) pairs at +0x10 (count at +0x48), and the material holds the text of the type-2 ones, in that order, at +0x40.
# Three of them are "this pass ONLY": gsys_cube_map_only (a stand-in the game draws into its reflection maps: the Temple of Time's
# Mt_CubeMapProxy, a plain box the size of the building), gsys_dynamic_depth_shadow_only and gsys_static_depth_shadow_only (a simple shape that
# only casts the shadow: its Mt_shadow). The viewer drew them as white sheets. read() leaves such a part out.
HELPER_ONLY = (0xd059a7cd0491bd2c, 0xdc034e4843e549c4, 0xa4dbbcbd0baf15a3)


# THE ICE COLOUR (a reported bug, 2026-11-15: the Ice Cavern's spinning blade drawn uncoloured, where it is ice). 3,513 materials replace their
# surface with a node graph of the shader's own (`ns_enable_overwrite_surface` 1, `ns_overwrite_surface_graph` <the graph's number>): 151 graphs, each its own recipe,
# compiled into the shader. ONE of them is the ice: graph 1968688363, on 20 models (the Ice Cavern's blade, sliding block, gate and chest stand, the icicles, red
# ice's clear kin, the blue fire bowl and its lid, Zora's Domain frozen over). Their colour pictures are grey; the ice's colour is two numbers of the material,
# `ns_param_color2` (the deep colour: a dark blue, the same on all) and `ns_param_color3` (the surface colour: a pale grey-blue on the blade, an icy cyan on the block).
# The editor cannot run the graph, so it lays the hue of the two colours, half and half, over the grey picture (the picture keeps its own light and dark): the game's own numbers, NOT the game's recipe (how it blends them
# by depth and angle is in the shader). The other 150 graphs are not read: a material of theirs is still drawn with its picture alone.
ICE_GRAPH = "1968688363"
_OVERWRITE = _GRAPH = None


def surface_tints(game, d):
    """{material name: "rrggbb"} for the model file `d`: the colour laid over a material's picture where its surface graph is the ice (ICE_GRAPH)"""
    global _OVERWRITE, _GRAPH
    names = hash_names(game)
    if _OVERWRITE is None:
        by = {n: h for h, n in names.items()}
        _OVERWRITE, _GRAPH = by.get("ns_enable_overwrite_surface"), by.get("ns_overwrite_surface_graph")
    if d[:4] != b"FRES": return {}
    q = lambda o: struct.unpack_from("<Q", d, o)[0]
    out = {}
    try:
        mdl = q(0x28)
        mats, n = q(mdl + 0x38), struct.unpack_from("<H", d, mdl + 0x6C)[0]
        for k in range(n):
            m = mats + k * 0xB0
            if d[m:m + 4] != b"FMAT": continue
            o = shader_options(d, m)
            if o.get(_OVERWRITE) != "1" or o.get(_GRAPH) != ICE_GRAPH: continue
            c = {}
            for h, typ, off in material_params(d, m):
                if names.get(h) in ("ns_param_color2", "ns_param_color3"): c[names[h]] = struct.unpack_from("<3f", d, off)
            if len(c) != 2: continue
            lin = [(a + b) / 2 for a, b in zip(c["ns_param_color2"], c["ns_param_color3"])]
            top = max(lin) or 1.0
            srgb = [max(0.0, min(1.0, v / top)) for v in lin]      # (the hue of the two colours, at full brightness: the picture keeps its own light and dark)
            srgb = [12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055 for v in srgb]      # (the numbers are linear light; the tint is a screen colour)
            out[_str(d, q(m + 0x08))] = "%02x%02x%02x" % tuple(int(round(v * 255)) for v in srgb)
    except (struct.error, IndexError):
        return out
    return out


def render_info(d, m):
    """{name hash: text} of a material's (at m) render info: the text ones (type 2), by the shader assign's own list"""
    q = lambda o: struct.unpack_from("<Q", d, o)[0]
    out = {}
    try:
        sa = q(q(m + 0x10))
        ri, n, a, k = q(sa + 0x10), struct.unpack_from("<H", d, sa + 0x48)[0], q(m + 0x40), 0
        if not (ri and a) or n > 96: return {}
        for i in range(n):
            if d[ri + i * 0x10 + 8] != 2: continue
            p = q(a + 8 * k)
            k += 1
            ln = struct.unpack_from("<H", d, p)[0]
            if ln > 64: return {}
            out[q(ri + i * 0x10)] = d[p + 2: p + 2 + ln].decode("latin1")
    except (struct.error, IndexError):
        return {}
    return out


def helper_only(d, m):
    """whether a material (at m) is drawn only into a helper pass (HELPER_ONLY), never into the picture"""
    ri = render_info(d, m)
    return any(ri.get(h) == "1" for h in HELPER_ONLY)


def alpha_rule(values):
    """from a material's render-info values: "cut" (alpha test on, or translucent: holes where the colour texture's alpha
    is low), "keep" (opaque or custom with alpha test off: alpha is other data, draw it solid), "" (not known: the
    texture decides, as before; also an opaque material with the unknown flag set)"""
    mi = next((i for i, v in enumerate(values) if v in MODES), None)
    if mi is None: return ""
    at = lambda o: values[mi + o] if mi + o < len(values) else ""
    if at(4) == "true" or values[mi] == "translucent": return "cut"
    if at(4) == "false" and at(16) != "1": return "keep"
    return ""


# THE SPIDER WEBS (a design decision, 2026-11-17). Every web in the game (10 materials:
# the Deku Tree's, the Shadow Temple's, Ganon's Castle's, the Bottom of the Well's candlestick and the Shadow Temple's spike board) replaces its surface with one of two
# graphs (WEB_GRAPHS). Their colour picture's alpha is soft and faint (Etc_Deku_SpiderWeb_B_Alb: 93% of it under one half) while the game's own alpha test cuts at
# one half too (gsys_alpha_test_ref_value 0.5), so the graph must raise the alpha before the test: the viewer, cutting the raw alpha at one half, kept only the
# knots. The number that fits is the material's `ns_param_scalar2` (8 on the big webs, 6 on the small ones, 16 on the spike board): taken as an alpha gain, so
# the viewer cuts at 0.5 / gain. The game's own number, NOT the game's recipe (the graph is compiled into the shader and not read): a guess from the numbers.
WEB_GRAPHS = ("598735793", "1209895774")
OVERWRITE_SURFACE, SURFACE_GRAPH, PARAM_SCALAR2 = 0x3f609df584020d72, 0x7f4cb29d66246452, 0xb61b3b19f9efd69f   # ns_enable_overwrite_surface, ns_overwrite_surface_graph, ns_param_scalar2
MAX_GAIN = 64.0


def alpha_gain(d, m):
    """the alpha gain of a web material (at m), or None (not a web, or no usable gain)"""
    o = shader_options(d, m)
    if o.get(OVERWRITE_SURFACE) != "1" or o.get(SURFACE_GRAPH) not in WEB_GRAPHS: return None
    for h, typ, off in material_params(d, m):
        if h == PARAM_SCALAR2 and off + 4 <= len(d):
            g = struct.unpack_from("<f", d, off)[0]
            return g if 1.0 < g <= MAX_GAIN else None
    return None


def material_modes(d):
    """each material's alpha rule (alpha_rule): "cut", "keep", or "" when not known; a web (alpha_gain) is "cut:<gain>" ("cut:8"):
    holes where its alpha times the gain is under one half"""
    if d[:4] != b"FRES": raise ValueError("not a BFRES")
    q = lambda o: struct.unpack_from("<Q", d, o)[0]
    mdl = q(0x28)
    if d[mdl: mdl + 4] != b"FMDL": raise ValueError("no model")
    mats, n_mat = q(mdl + 0x38), struct.unpack_from("<H", d, mdl + 0x6C)[0]
    out = []
    for k in range(n_mat):
        a, values = q(mats + k * 0xB0 + 0x40), []
        for i in range(48):
            if not a or a + 8 * i + 8 > len(d): break
            p = q(a + 8 * i)
            if not p or p + 2 >= len(d): break
            n = struct.unpack_from("<H", d, p)[0]
            if n > 64 or p + 2 + n >= len(d) or d[p + 2 + n] != 0: break
            v = d[p + 2: p + 2 + n]
            if not all(32 <= c < 127 for c in v): break
            values.append(v.decode())
        rule = alpha_rule(values)
        if rule != "keep":
            try: g = alpha_gain(d, mats + k * 0xB0)
            except (struct.error, IndexError): g = None
            if g: rule = "cut:%g" % round(g, 3)
        out.append(rule)
    return out


def material_names(d):
    """each material's name, by material index (the "m" of read()'s shapes); the material clips name these"""
    if d[:4] != b"FRES": raise ValueError("not a BFRES")
    q = lambda o: struct.unpack_from("<Q", d, o)[0]
    mdl = q(0x28)
    if d[mdl: mdl + 4] != b"FMDL": raise ValueError("no model")
    mats, n_mat = q(mdl + 0x38), struct.unpack_from("<H", d, mdl + 0x6C)[0]
    return [_str(d, q(mats + k * 0xB0 + 0x08)) if d[mats + k * 0xB0: mats + k * 0xB0 + 4] == b"FMAT" else "" for k in range(n_mat)]


def read(d, lod=0, skin=False, tangents=False):
    """[{name, material, texture, mode (alpha_rule), positions [(x,y,z)], normals, uvs [(u,v)], bake_uvs [(u,v)] (lightmap, or []), indices [int]}] for the file's first
    model, at that level of detail (or the most detailed one it has below it). texture: the material's colour texture
    name ("" if none, or see albedo()); normal_map: its normal map's name ("" if none).
    skin=True: each shape also has "skin": (uint16 [n, 4] bone indices into bones(d), uint8 [n, 4] weights summing to
    255) for its vertices (the 4 largest influences), or None (packed shapes: not read). skin=8: the same, 8 wide (all the file has).
    tangents=True: each shape also has "tangents": float [n, 4] (the file's own _t0, turned as the normals are; w +1 or -1), or None when it has none."""
    if d[:4] != b"FRES": raise ValueError("not a BFRES")
    q = lambda o: struct.unpack_from("<Q", d, o)[0]
    try: modes = material_modes(d)
    except (ValueError, struct.error): modes = []
    buf_info = q(0xB0)
    data_at = q(buf_info + 8)
    mdl = q(0x28)
    if d[mdl: mdl + 4] != b"FMDL": raise ValueError("no model")
    vbs, shps = q(mdl + 0x20), q(mdl + 0x28)
    n_vb, n_shp, n_mat = struct.unpack_from("<HHH", d, mdl + 0x68)
    vbuf_cache = {}
    bone_world, matrix_bone = skeleton(d, mdl)
    mats = q(mdl + 0x38)
    textures = []   # material -> (its colour texture, its normal map, what a shape draws: the colour, or water_marker())
    helper = [helper_only(d, mats + k * 0xB0) for k in range(n_mat)]      # (a part of the game's helper passes only: HELPER_ONLY)
    # (a material the file marks not visible, its flags' first bit off: 10 of the game's 21,330, each a part the game shows only in some state.
    # Nabooru's Mt_Skin_Off is her skin under her clothes: drawn, it poked through her sleeves, gloves and belt as orange patches (a reported
    # bug, 2026-11-18). Also a Freezard's broken pieces, a bottle's cork, Link's hair under a hat.)
    hidden = [d[mats + k * 0xB0: mats + k * 0xB0 + 4] == b"FMAT" and not struct.unpack_from("<I", d, mats + k * 0xB0 + 4)[0] & 1 for k in range(n_mat)]
    for k in range(n_mat):
        m = mats + k * 0xB0
        names = [_str(d, q(q(m + 0x20) + 8 * i)) for i in range(d[m + 0xA3])] if q(m + 0x20) else []
        colour = albedo(names, _str(d, q(m + 0x08)))
        colour = poison_marker(d, m, names) or colour      # (the poison bog: its own sum, not its first picture, which is a hue ramp: drawn red)
        if colour.startswith("@eye:"):      # (the eyeball's own numbers ride with its pictures' names: "@eye:<iris>:<sclera>:<mask>:<scalar3>:<h>,<s>,<v>,<w>:<scalar2>")
            colour += ":" + _eye_text(*eye_look(d, m))
        elif colour.startswith("@add:"):    # (a glow's strength rides with its picture's name: "@add:<emc>:<strength>"; an eye's highlight also ":<scalar0>:<scalar3>")
            colour += ":%g" % round(emission(d, m), 3)
            if "Eye_Outer" in _str(d, q(m + 0x08)): colour += ":%g:%g" % tuple(round(v, 3) for v in highlight_place(d, m))
        terra = terra_blend(d, m, names) if colour == "@terrain" or (colour and not colour.startswith("@")) else None
        if colour == "@terrain":      # (two terrain layers, TERRA_PAIR_GRAPH: its own colour is a layer too. Any other terrain blend stays "@terrain")
            terra = terra if terra and "own" in terra else None
            if terra: colour = f"MaterialAlb#{terra['own']}"
        textures.append((colour, normal_map(names, colour), water_marker(d, m) if colour == "@water" else colour,
                         mixed(d, m, names) if colour and not colour.startswith("@") else None, terra))

    def vertex_buffer(i):
        """the buffer's attributes: name -> (data address, format, stride)"""
        if i in vbuf_cache: return vbuf_cache[i]
        v = vbs + i * 0x58
        attrs_at, sizes_at, strides_at = q(v + 0x08), q(v + 0x30), q(v + 0x38)
        offset = struct.unpack_from("<I", d, v + 0x48)[0]
        n_attr, n_buf = d[v + 0x4C], d[v + 0x4D]
        starts, at = [], data_at + offset
        for b in range(n_buf):
            starts.append(at)
            size = struct.unpack_from("<I", d, sizes_at + b * 0x10)[0]
            at += size + (-size % 8)
        out = {}
        for a in range(n_attr):
            ao = attrs_at + a * 0x10
            fmt, off, b = struct.unpack_from("<IHH", d, ao + 8)
            out[_str(d, q(ao))] = (starts[b] + off, fmt, struct.unpack_from("<I", d, strides_at + b * 0x10)[0])
        vbuf_cache[i] = out
        return out

    shapes = []
    packed_blocks = None
    for s in range(n_shp):
        so = shps + s * 0x60
        if d[so: so + 4] != b"FSHP": raise ValueError("shape record not found")
        mat, vbi = struct.unpack_from("<H", d, so + 0x52)[0], struct.unpack_from("<H", d, so + 0x56)[0]
        if mat < len(helper) and (helper[mat] or hidden[mat]): continue
        n_mesh = d[so + 0x5B]
        bone, skin_count = struct.unpack_from("<H", d, so + 0x54)[0], d[so + 0x5A]
        skin_data = None
        tan = None
        if struct.unpack_from("<I", d, so + 4)[0] & 0x10:   # (packed: meshlets, see oot.packed)
            if packed_blocks is None: packed_blocks = packed.blocks(d)
            try:
                pos, nrm, uvs, idx, bk = packed.decode(d, *packed_blocks[s], lod)
            except (ValueError, IndexError, struct.error) as e:
                raise Packed(f"packed shape {s}: {e}") from e
            if not len(idx): continue
            vb, uv_list, idx, blend_c = {}, [tuple(u) for u in uvs.tolist()], idx.tolist(), []
            bake_list = [tuple(u) for u in bk.tolist()]   # (the lightmap coordinates: packed's third set)
        else:
            if n_mesh == 0: continue
            mesh = q(so + 0x18) + min(lod, max(0, n_mesh - 1)) * 0x38
            ioff, prim, ifmt, icount, first = struct.unpack_from("<IIIII", d, mesh + 0x20)
            if prim != 3: continue   # (triangles only)
            code, size = {0: ("B", 1), 1: ("H", 2), 2: ("I", 4)}[ifmt]
            idx = struct.unpack_from("<%d%s" % (icount, code), d, data_at + ioff)
            vb = {k: v for k, v in vertex_buffer(vbi).items() if (v[1] >> 8) in LAYOUT or (v[1] >> 8) == 0x0E}
            if "_p0" not in vb or not idx: continue   # (attributes in a layout this reader doesn't know count as missing)
            lo, hi = first + min(idx), first + max(idx)   # (only the vertices this level of detail uses)
            get = lambda name: _decode(d, vb[name][0] + lo * vb[name][2], vb[name][1], hi - lo + 1, vb[name][2])
            pos = np.array([p[:3] for p in get("_p0")], dtype=np.float64)
            nrm = np.array([n[:3] for n in get("_n0")], dtype=np.float64) if "_n0" in vb else None
            uv_list = [u[:2] for u in get("_u0")] if "_u0" in vb else []
            # (a ground that blends in a terrain layer by its vertex colour's red: TERRA_BLEND. Only for those: the rest never decode it)
            blend_c = [c[0] for c in get("_c0")] if "_c0" in vb and mat < len(textures) and textures[mat][4] else []
            bake_list = [u[:2] for u in get("bake")] if "bake" in vb else []   # (lightmap coordinates: oot.bake)
            idx = [i + first - lo for i in idx]
            if tangents and "_t0" in vb:
                tan = np.array(_tangent4(d, vb["_t0"][0] + lo * vb["_t0"][2], vb["_t0"][1], hi - lo + 1, vb["_t0"][2]), dtype=np.float64)
            if skin:
                try: skin_data = _skin(skin_count, bone, get, vb, matrix_bone, len(bone_world), len(pos), 8 if skin == 8 and skin is not True else 4)
                except (KeyError, ValueError, IndexError, struct.error): skin_data = None
        mats_v = None   # (a matrix per vertex, or one for all)
        if skin_count == 0 and bone < len(bone_world):
            mats_v = bone_world[bone][None]
        elif skin_count == 1 and "_i0" in vb and matrix_bone:
            pick = [matrix_bone[min(int(i[0]), len(matrix_bone) - 1)] for i in get("_i0")]
            mats_v = np.array([bone_world[b] if b < len(bone_world) else np.eye(4) for b in pick])
        if mats_v is not None:
            pos = np.einsum("nij,nj->ni", np.broadcast_to(mats_v[:, :3, :3], (len(pos), 3, 3)), pos) +                 np.broadcast_to(mats_v[:, :3, 3], (len(pos), 3))
            if nrm is not None and len(nrm):
                nrm = np.einsum("nij,nj->ni", np.broadcast_to(mats_v[:, :3, :3], (len(nrm), 3, 3)), nrm)
                nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-9)
            if tan is not None and len(tan):
                tan[:, :3] = np.einsum("nij,nj->ni", np.broadcast_to(mats_v[:, :3, :3], (len(tan), 3, 3)), tan[:, :3])
                tan[:, :3] /= np.maximum(np.linalg.norm(tan[:, :3], axis=1, keepdims=True), 1e-9)
        shapes.append({"name": _str(d, q(so + 0x08)), "material": mat,
                       "texture": textures[mat][2] if mat < len(textures) else "",
                       "normal_map": textures[mat][1] if mat < len(textures) else "",
                       "mixed": textures[mat][3] if mat < len(textures) else None,      # ((colour pictures, tiling scale) of a mixed colour, or None)
                       "terra": textures[mat][4] if mat < len(textures) and blend_c else None,      # (a terrain layer blended in: TERRA_BLEND, or None)
                       "blend_c": blend_c,      # (per vertex: its colour's red, for "terra")
                       "mode": modes[mat] if mat < len(modes) else "",
                       "positions": [tuple(p) for p in pos.tolist()],
                       "normals": [tuple(n) for n in nrm.tolist()] if nrm is not None else [],
                       "uvs": uv_list,
                       "bake_uvs": bake_list,
                       "indices": idx, **({"skin": skin_data} if skin else {}), **({"tangents": tan} if tangents else {})})
    return shapes


_names = {}


def hash_names(game):
    """{shader parameter / option hash: name} from the game's Shader/ExternalBinaryString.bfres.zs: a sorted array of 455 hashes at 0xE0, and a dictionary at 0xF28 (16-byte entries:
    u32 ref, u16 left, u16 right, u64 name pointer; entry 0 is the root); hash i is named by dictionary entry i - 1 (checked against ns_tex_mtx0 / ns_tex_mtx1), the names being
    u16-length strings. The first two hashes have no name here."""
    if not _names:
        d = game.read("Shader/ExternalBinaryString.bfres.zs")[0]
        for i in range(2, 455):
            h = struct.unpack_from("<Q", d, 0xE0 + 8 * i)[0]
            p = struct.unpack_from("<Q", d, 0xF28 + 16 * (i - 1) + 8)[0]
            ln = struct.unpack_from("<H", d, p)[0]
            _names[h] = d[p + 2:p + 2 + ln].decode("latin1")
    return _names


def material_params(d, m):
    """a material's (at m) shader parameters: [(name hash, type, data offset)] from the shader assign's list (see texture_matrices); the values are at the material's parameter data + offset"""
    q = lambda o: struct.unpack_from("<Q", d, o)[0]
    try:
        sa = q(q(m + 0x10))
        pa, n, data = q(sa + 0x20), struct.unpack_from("<H", d, sa + 0x4A)[0], q(m + 0x58)
        out = []
        for i in range(n):
            e = pa + i * 0x18
            off, typ = struct.unpack_from("<HH", d, e + 0x10)
            out.append((q(e + 8), typ, data + off))
        return out
    except (struct.error, IndexError):
        return []
