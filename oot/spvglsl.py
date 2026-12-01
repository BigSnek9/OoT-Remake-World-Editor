"""THE GAME'S OWN SHADERS IN THE BROWSER (a design decision, 2026-11-18: the real thing rendered, as an option a
user turns on, read from their own recomp and never shipped).

The recomp (Hookshot / HeyListen) turns each of the game's GPU programs into standard SPIR-V the first time the game draws it and keeps it in
`hookshot_programs.bin` beside the game (oot/gameshaders.py finds and reads it). WebGL2 cannot take SPIR-V, so this turns one stage of such a program
into GLSL ES 3.00, the language WebGL2 compiles. Nothing of the game ships with the editor: the text is made on the player's PC from their own files.

    translate(words, stage) -> {"source": GLSL (no #version line), "layout": what the page must feed it}

How the program's parts become WebGL's:
  - the game's constant buffers (`c0` … `c18`, each seen by the translator as up to 64 KB of uints, floats or uint pairs) and its storage buffers
    (`ssbo0` …) each become ONE uniform block of 4095 uvec4 and a spare one (64 KB), read by byte offset; the page fills them (layout "buffers").
    WebGL2 allows 12 blocks a stage (an NPC's skin uses 7 + 4).
  - its textures keep their binding numbers in their names (`ft15` is the fragment stage's binding 15; layout "samplers" says which picture the game
    keeps there: `fs_tex2_20` is the handle at byte 0x20 of the game's texture buffer).
  - its inputs and outputs by location: `attr<n>` the vertex stage's inputs, `vary<n>` between the stages, `frag<n>` the colours written.
  - the subgroup instructions some programs use (one lane reading another's value) are taken as a subgroup of one lane: a shared value is the lane's own.
    The layout says when a program had any ("approx").
  - every loop stops after `sp_loop_cap` turns, a uniform the page sets (layout "loopCap"; fed numbers the game would not give it, a loop could
    otherwise run forever and the browser lose the GPU). A uniform, not a number in the text: Direct3D's compiler tries to unroll a loop whose
    end it can see, and a 300 KB program unrolled hangs the GPU process just the same. Not set, it is 0 and no loop runs.
  - `/*POST*/` marks every place main() ends, where the page may add its own last step (a tone map, a flip of the depth range).
  - reads through pointers into the game's memory (the light lists some skin and cloth programs walk, addressed by 64-bit numbers from the
    driver's block): there is no game memory here, so each such read gives 0 and each write is dropped; the 64-bit numbers that make the
    addresses keep their low 32 bits. The layout says when a program had any ("approx": "game memory reads as 0").
  - what a program writes to a storage buffer (a note for a later pass of the game's) is dropped: WebGL's blocks are read only ("approx").
Not handled (raises Unsupported; the page keeps its own look for that material): arrays of cube textures, gathers with offsets, mesh shaders,
switch statements.

Read only: works on the words it is given."""
import re
import struct

OPS = {65: ("AccessChain", 3), 68: ("ArrayLength", 3), 205: ("BitCount", 3), 201: ("BitFieldInsert", 3), 202: ("BitFieldSExtract", 3),
       203: ("BitFieldUExtract", 3), 204: ("BitReverse", 3), 124: ("Bitcast", 3), 199: ("BitwiseAnd", 3), 197: ("BitwiseOr", 3), 198: ("BitwiseXor", 3),
       249: ("Branch", 0), 250: ("BranchConditional", 0), 17: ("Capability", 0), 80: ("CompositeConstruct", 3), 81: ("CompositeExtract", 3),
       82: ("CompositeInsert", 3), 43: ("Constant", 3), 44: ("ConstantComposite", 3), 42: ("ConstantFalse", 3), 46: ("ConstantNull", 3),
       41: ("ConstantTrue", 3), 224: ("ControlBarrier", 0), 110: ("ConvertFToS", 3), 109: ("ConvertFToU", 3), 111: ("ConvertSToF", 3),
       112: ("ConvertUToF", 3), 120: ("ConvertUToPtr", 3), 210: ("DPdxFine", 3), 211: ("DPdyFine", 3), 207: ("DPdx", 3), 208: ("DPdy", 3),
       209: ("Fwidth", 3), 212: ("FwidthFine", 3), 213: ("DPdxCoarse", 3), 214: ("DPdyCoarse", 3),
       71: ("Decorate", 0), 5380: ("DemoteToHelperInvocation", 0), 15: ("EntryPoint", 0), 16: ("ExecutionMode", 0), 12: ("ExtInst", 3),
       11: ("ExtInstImport", 1), 10: ("Extension", 0), 129: ("FAdd", 3), 115: ("FConvert", 3), 136: ("FDiv", 3), 133: ("FMul", 3), 131: ("FSub", 3),
       127: ("FNegate", 3), 141: ("FMod", 3), 140: ("FRem", 3), 180: ("FOrdEqual", 3), 182: ("FOrdNotEqual", 3), 186: ("FOrdGreaterThan", 3),
       190: ("FOrdGreaterThanEqual", 3), 184: ("FOrdLessThan", 3), 188: ("FOrdLessThanEqual", 3), 181: ("FUnordEqual", 3), 187: ("FUnordGreaterThan", 3),
       191: ("FUnordGreaterThanEqual", 3), 185: ("FUnordLessThan", 3), 189: ("FUnordLessThanEqual", 3), 183: ("FUnordNotEqual", 3), 54: ("Function", 3),
       57: ("FunctionCall", 3), 56: ("FunctionEnd", 0), 55: ("FunctionParameter", 3), 335: ("GroupNonUniformAny", 3), 334: ("GroupNonUniformAll", 3),
       339: ("GroupNonUniformBallot", 3), 337: ("GroupNonUniformBroadcast", 3), 338: ("GroupNonUniformBroadcastFirst", 3),
       345: ("GroupNonUniformShuffle", 3), 336: ("GroupNonUniformAllEqual", 3), 333: ("GroupNonUniformElect", 3),
       128: ("IAdd", 3), 149: ("IAddCarry", 3), 150: ("ISubBorrow", 3), 170: ("IEqual", 3), 132: ("IMul", 3), 171: ("INotEqual", 3), 130: ("ISub", 3),
       100: ("Image", 3), 96: ("ImageGather", 3), 105: ("ImageQueryLod", 3), 103: ("ImageQuerySizeLod", 3), 104: ("ImageQuerySize", 3),
       106: ("ImageQueryLevels", 3), 95: ("ImageFetch", 3), 90: ("ImageSampleDrefExplicitLod", 3), 89: ("ImageSampleDrefImplicitLod", 3),
       88: ("ImageSampleExplicitLod", 3), 87: ("ImageSampleImplicitLod", 3), 156: ("IsNan", 3), 157: ("IsInf", 3), 248: ("Label", 1), 61: ("Load", 3),
       167: ("LogicalAnd", 3), 168: ("LogicalNot", 3), 166: ("LogicalOr", 3), 164: ("LogicalEqual", 3), 165: ("LogicalNotEqual", 3), 246: ("LoopMerge", 0),
       72: ("MemberDecorate", 0), 6: ("MemberName", 0), 14: ("MemoryModel", 0), 5: ("Name", 0), 200: ("Not", 3), 245: ("Phi", 3), 253: ("Return", 0),
       254: ("ReturnValue", 0), 114: ("SConvert", 3), 135: ("SDiv", 3), 134: ("UDiv", 3), 139: ("SMod", 3), 137: ("UMod", 3), 138: ("SRem", 3),
       173: ("SGreaterThan", 3), 175: ("SGreaterThanEqual", 3), 177: ("SLessThan", 3), 179: ("SLessThanEqual", 3), 126: ("SNegate", 3),
       169: ("Select", 3), 247: ("SelectionMerge", 0), 196: ("ShiftLeftLogical", 3), 195: ("ShiftRightArithmetic", 3), 194: ("ShiftRightLogical", 3),
       62: ("Store", 0), 28: ("TypeArray", 1), 20: ("TypeBool", 1), 22: ("TypeFloat", 1), 33: ("TypeFunction", 1), 25: ("TypeImage", 1),
       21: ("TypeInt", 1), 32: ("TypePointer", 1), 29: ("TypeRuntimeArray", 1), 27: ("TypeSampledImage", 1), 30: ("TypeStruct", 1),
       23: ("TypeVector", 1), 19: ("TypeVoid", 1), 24: ("TypeMatrix", 1), 26: ("TypeSampler", 1), 113: ("UConvert", 3), 172: ("UGreaterThan", 3),
       174: ("UGreaterThanEqual", 3), 176: ("ULessThan", 3), 178: ("ULessThanEqual", 3), 255: ("Unreachable", 0), 59: ("Variable", 3),
       77: ("VectorExtractDynamic", 3), 78: ("VectorInsertDynamic", 3), 79: ("VectorShuffle", 3), 252: ("Kill", 0), 4416: ("TerminateInvocation", 0),
       1: ("Undef", 3), 3: ("Source", 0), 4: ("SourceExtension", 0), 7: ("String", 1), 8: ("Line", 0), 317: ("NoLine", 0), 330: ("ModuleProcessed", 0),
       148: ("Dot", 3), 142: ("VectorTimesScalar", 3), 83: ("CopyObject", 3), 154: ("Any", 3), 155: ("All", 3), 251: ("Switch", 0),
       331: ("ExecutionModeId", 0), 332: ("DecorateId", 0), 151: ("UMulExtended", 3), 152: ("SMulExtended", 3), 160: ("Ordered", 3),
       161: ("Unordered", 3), 117: ("ConvertPtrToU", 3), 5341: ("DecorateString", 0), 400: ("CopyLogical", 3), 4421: ("SubgroupBallotKHR", 3), 228: ("MemoryBarrier", 0)}

# GLSL.std.450 -> (GLSL ES name or None, how: "f" float function, "i"/"u" an integer one whose arguments are cast to int / uint)
EXT = {1: ("round", "f"), 2: ("roundEven", "f"), 3: ("trunc", "f"), 4: ("abs", "f"), 5: ("abs", "i"), 6: ("sign", "f"), 7: ("sign", "i"),
       8: ("floor", "f"), 9: ("ceil", "f"), 10: ("fract", "f"), 11: ("radians", "f"), 12: ("degrees", "f"), 13: ("sin", "f"), 14: ("cos", "f"),
       15: ("tan", "f"), 16: ("asin", "f"), 17: ("acos", "f"), 18: ("atan", "f"), 19: ("sinh", "f"), 20: ("cosh", "f"), 21: ("tanh", "f"),
       25: ("atan", "f"), 26: ("pow", "f"), 27: ("exp", "f"), 28: ("log", "f"), 29: ("exp2", "f"), 30: ("log2", "f"), 31: ("sqrt", "f"),
       32: ("inversesqrt", "f"), 37: ("min", "f"), 38: ("min", "u"), 39: ("min", "i"), 40: ("max", "f"), 41: ("max", "u"), 42: ("max", "i"),
       43: ("clamp", "f"), 44: ("clamp", "u"), 45: ("clamp", "i"), 46: ("mix", "f"), 48: ("step", "f"), 49: ("smoothstep", "f"), 50: ("FMA", "f"),
       56: ("packSnorm2x16", "f"), 57: ("packUnorm2x16", "f"), 58: ("packHalf2x16", "f"), 60: ("unpackSnorm2x16", "u"), 61: ("unpackUnorm2x16", "u"),
       62: ("unpackHalf2x16", "u"), 55: ("sp_packUnorm4x8", "f"), 54: ("sp_packSnorm4x8", "f"), 64: ("sp_unpackUnorm4x8", "u"),
       63: ("sp_unpackSnorm4x8", "u"), 66: ("length", "f"), 67: ("distance", "f"), 68: ("cross", "f"), 69: ("normalize", "f"), 71: ("reflect", "f"),
       72: ("refract", "f"), 70: ("faceforward", "f"), 75: ("sp_findUMsb", "u"), 74: ("sp_findSMsb", "i"), 73: ("sp_findLsb", "u"),
       79: ("min", "f"), 80: ("max", "f"), 81: ("clamp", "f"), 53: ("sp_ldexp", "f")}

BUILTIN_IN = {15: "gl_FragCoord", 17: "gl_FrontFacing", 42: "gl_VertexID", 43: "gl_InstanceID", 5: "gl_VertexID", 6: "gl_InstanceID",
              4424: "0", 4425: "0", 4426: "0", 41: "0u", 4416: "uvec4(1u, 0u, 0u, 0u)", 4417: "uvec4(1u, 0u, 0u, 0u)", 4418: "uvec4(0u)",
              4419: "uvec4(1u, 0u, 0u, 0u)", 4420: "uvec4(0u)", 23: "false", 16: "vec2(0.5)", 18: "0", 19: "vec2(0.5)"}
BUILTIN_OUT = {0: "gl_Position", 1: "gl_PointSize", 22: "gl_FragDepth"}
# TABLE: a table of textures picked by a number the program works out (Longshot 3 and HeyListen 0.4.3 draw an eye so: `fs_tex0_00x64`, 64 of them, the
# number read from the game's memory). WebGL can pick a texture only by a number written in the text, so the table becomes its first TABLE textures,
# each its own uniform (`ft<binding>_<n>`, layout "samplers" with "table": n), and each read of it a choice among them by the number. The page puts
# the material's textures in them in the order the program's number counts them (oot/gameshaders.py).
TABLE = 8
BLOCK_UVEC4 = 4095      # (with one more uvec4 after it, 64 KB: WebGL2's least largest uniform block. The second member keeps Chrome's Direct3D back
                        # end from making the block a "structured buffer" (it does for a block that is one big array): as those, an NPC's skin
                        # program used 27 texture slots and drawing it reset the GPU (2026-11-18); as plain constant buffers it draws)

HELPERS = {
    "sp_bfeU": "uint sp_bfeU(uint b, int o, int c) { if (c <= 0) return 0u; uint s = b >> uint(o); return c >= 32 ? s : s & ((1u << uint(c)) - 1u); }",
    "sp_bfeS": "int sp_bfeS(int b, int o, int c) { if (c <= 0) return 0; if (o + c >= 32) return b >> o; int s = 32 - c - o; return (b << s) >> (32 - c); }",
    "sp_bfi": "uint sp_bfi(uint b, uint n, int o, int c) { if (c <= 0) return b; uint m = (c >= 32 ? 0xffffffffu : ((1u << uint(c)) - 1u)) << uint(o); return (b & ~m) | ((n << uint(o)) & m); }",
    "sp_bitCount": "uint sp_bitCount(uint v) { v = v - ((v >> 1) & 0x55555555u); v = (v & 0x33333333u) + ((v >> 2) & 0x33333333u); return (((v + (v >> 4)) & 0x0F0F0F0Fu) * 0x01010101u) >> 24; }",
    "sp_bitReverse": "uint sp_bitReverse(uint v) { v = ((v >> 1) & 0x55555555u) | ((v & 0x55555555u) << 1); v = ((v >> 2) & 0x33333333u) | ((v & 0x33333333u) << 2); v = ((v >> 4) & 0x0F0F0F0Fu) | ((v & 0x0F0F0F0Fu) << 4); v = ((v >> 8) & 0x00FF00FFu) | ((v & 0x00FF00FFu) << 8); return (v >> 16) | (v << 16); }",
    "sp_findUMsb": "int sp_findUMsb(uint v) { if (v == 0u) return -1; int r = 0; if (v >= 0x10000u) { v >>= 16; r += 16; } if (v >= 0x100u) { v >>= 8; r += 8; } if (v >= 0x10u) { v >>= 4; r += 4; } if (v >= 0x4u) { v >>= 2; r += 2; } if (v >= 0x2u) r += 1; return r; }",
    "sp_findSMsb": "int sp_findSMsb(int v) { return sp_findUMsb(uint(v < 0 ? ~v : v)); }",
    "sp_findLsb": "int sp_findLsb(uint v) { if (v == 0u) return -1; return sp_findUMsb(v & (~v + 1u)); }",
    "sp_packUnorm4x8": "uint sp_packUnorm4x8(vec4 v) { uvec4 u = uvec4(round(clamp(v, 0.0, 1.0) * 255.0)); return u.x | (u.y << 8) | (u.z << 16) | (u.w << 24); }",
    "sp_packSnorm4x8": "uint sp_packSnorm4x8(vec4 v) { uvec4 u = uvec4(ivec4(round(clamp(v, -1.0, 1.0) * 127.0)) & 0xff); return u.x | (u.y << 8) | (u.z << 16) | (u.w << 24); }",
    "sp_unpackUnorm4x8": "vec4 sp_unpackUnorm4x8(uint p) { return vec4(uvec4(p, p >> 8, p >> 16, p >> 24) & 0xffu) / 255.0; }",
    "sp_unpackSnorm4x8": "vec4 sp_unpackSnorm4x8(uint p) { ivec4 i = (ivec4(uvec4(p << 24, p << 16, p << 8, p)) >> 24); return clamp(vec4(i) / 127.0, -1.0, 1.0); }",
    "sp_ldexp": "float sp_ldexp(float x, int e) { return x * exp2(float(e)); }",
}
NEEDS = {"sp_findSMsb": ["sp_findUMsb"], "sp_findLsb": ["sp_findUMsb"]}




_T = re.compile(r"\bt\d+\b")
_SET = re.compile(r"^\s*(t\d+)(?:\.[xyzw]+)? = (.*);$")
_DECL = re.compile(r"^(\s*\w+ )(t\d+(?:, t\d+)*);$")
_CALL = re.compile(r"\bfn\d+\(")


def prune(lines):
    """a function's lines without the work nothing reads: every value here has one variable ("tN = ...;"), so a value no kept line reads,
    and what only it read, goes; then the ifs left empty. The game's programs carry a lot of it once the game's memory is taken out (a
    Goron's vertex program: 3,830 lines to about 1,300), and the browser compiles every line. Calls and all other statements stay."""
    lines = list(lines)
    while True:
        sets, roots = {}, set()
        for i, l in enumerate(lines):
            m = _SET.match(l)
            if m and not _CALL.search(m.group(2)): sets.setdefault(m.group(1), []).append((i, _T.findall(m.group(2))))
            elif not _DECL.match(l): roots.update(_T.findall(l))
        live, todo = set(), list(roots)
        while todo:
            v = todo.pop()
            if v in live: continue
            live.add(v)
            for _i, reads in sets.get(v, ()): todo.extend(reads)
        drop = {i for v, d in sets.items() if v not in live for i, _r in d}
        out = [l for i, l in enumerate(lines) if i not in drop]
        # ifs with nothing in them
        changed, k, res = bool(drop), 0, []
        while k < len(out):
            a = out[k].strip()
            if a.startswith("if (") and a.endswith("{") and k + 1 < len(out):
                b = out[k + 1].strip()
                if b == "}": k += 2; changed = True; continue
                if b == "} else {" and k + 2 < len(out) and out[k + 2].strip() == "}": k += 3; changed = True; continue
            if a == "} else {" and k + 1 < len(out) and out[k + 1].strip() == "}":
                res.append(out[k + 1]); k += 2; changed = True; continue
            res.append(out[k]); k += 1
        lines = res
        if not changed: break
    used = set()
    for l in lines:
        if not _DECL.match(l): used.update(_T.findall(l))
    final = []
    for l in lines:
        m = _DECL.match(l)
        if m:
            keep = [v for v in m.group(2).split(", ") if v in used]
            if keep: final.append(m.group(1) + ", ".join(keep) + ";")
        else: final.append(l)
    return final


class Unsupported(Exception):
    pass


def words_of(blob):
    """bytes -> list of u32 words"""
    return list(struct.unpack("<%dI" % (len(blob) // 4), blob[:len(blob) // 4 * 4]))


def _string(ws):
    b = b"".join(struct.pack("<I", w) for w in ws)
    return b.split(b"\0")[0].decode("utf8", "replace")


def _f32(bits):
    return struct.unpack("<f", struct.pack("<I", bits & 0xffffffff))[0]


def flit(bits):
    """a float's bits as a GLSL literal that reads back to the same float"""
    f = _f32(bits)
    if f != f or f in (float("inf"), float("-inf")) or (bits & 0x7f800000) == 0 and bits & 0x7fffff:
        return "uintBitsToFloat(0x%08xu)" % (bits & 0xffffffff)
    r = repr(f)
    if "e" not in r and "." not in r: r += ".0"
    return "(%s)" % r if r.startswith("-") else r


class Translator:
    def __init__(self, words, stage):
        if words[0] != 0x07230203: raise Unsupported("not SPIR-V")
        self.stage = stage      # "vertex" / "fragment"
        self.p = "v" if stage == "vertex" else "f"
        self.types, self.consts, self.names, self.decor, self.mdecor = {}, {}, {}, {}, {}
        self.globals, self.funcs, self.ext = {}, [], set()
        self.helpers, self.approx = set(), set()
        self.tsel = {}      # a picked texture of a table (see TABLE): its stand-in value -> (uniform names, kind, index expression)
        self.entry = None
        self._parse(words)

    # ---- reading ------------------------------------------------------------------------------------------------------------------------------
    def _parse(self, w):
        at, fn, blk = 5, None, None
        while at < len(w):
            n, op = w[at] >> 16, w[at] & 0xffff
            if n == 0: raise Unsupported("a broken instruction")
            ws = w[at + 1:at + n]
            at += n
            if op not in OPS: raise Unsupported("instruction %d" % op)
            name, shape = OPS[op]
            rt = rid = None
            k = 0
            if shape & 2: rt, k = ws[0], 1
            if shape & 1: rid, k = ws[k], k + 1
            a = ws[k:]
            if name == "Name": self.names[ws[0]] = _string(ws[1:])
            elif name == "Decorate": self.decor.setdefault(ws[0], {})[ws[1]] = ws[2:]
            elif name == "MemberDecorate": self.mdecor.setdefault(ws[0], {}).setdefault(ws[1], {})[ws[2]] = ws[3:]
            elif name == "EntryPoint": self.entry = ws[1]
            elif name == "Capability":
                if ws[0] in (5250, 5251, 5273, 5274, 5282, 5283, 5284, 5289): raise Unsupported("capability %d" % ws[0])
            elif name == "ExtInstImport": self.ext.add(rid)
            elif name.startswith("Type"): self.types[rid] = (name[4:],) + tuple(a)
            elif name in ("Constant", "ConstantTrue", "ConstantFalse", "ConstantNull", "ConstantComposite", "Undef") and fn is None:
                self.consts[rid] = (name, rt, a)
            elif name == "Variable" and fn is None: self.globals[rid] = (rt, a[0])
            elif name == "Function":
                fn = {"id": rid, "rt": rt, "params": [], "blocks": [], "order": [], "vars": []}
                self.funcs.append(fn)
            elif name == "FunctionParameter": fn["params"].append((rid, rt))
            elif name == "FunctionEnd": fn = blk = None
            elif name == "Label":
                blk = {"id": rid, "insts": [], "merge": None, "loop": None, "term": None, "phis": []}
                fn["blocks"].append(blk)
            elif fn is not None:
                inst = (name, rt, rid, a)
                if name == "Variable": fn["vars"].append(inst); continue
                if name == "Undef": self.consts[rid] = ("Undef", rt, a); continue
                if name == "SelectionMerge": blk["merge"] = a[0]
                elif name == "LoopMerge": blk["loop"] = (a[0], a[1])
                elif name == "Phi": blk["phis"].append(inst)
                elif name in ("Branch", "BranchConditional", "Return", "ReturnValue", "Unreachable", "Kill", "TerminateInvocation", "Switch"):
                    blk["term"] = inst
                else: blk["insts"].append(inst)

    # ---- types --------------------------------------------------------------------------------------------------------------------------------
    def t(self, tid):
        """the GLSL name of a value type"""
        ty = self.types[tid]
        k = ty[0]
        if k == "Bool": return "bool"
        if k == "Float": return "float"
        if k == "Int":
            if ty[1] == 64: self.approx.add("64-bit numbers as their low 32 bits")
            return "int" if ty[2] else "uint"
        if k == "Vector":
            s = self.t(ty[1])
            return {"float": "vec", "int": "ivec", "uint": "uvec", "bool": "bvec"}[s] + str(ty[2])
        if k == "Void": return "void"
        if k == "Struct": return "S%d" % tid
        raise Unsupported("a value of type %s" % k)

    def scalar(self, tid):
        ty = self.types[tid]
        return self.t(ty[1]) if ty[0] == "Vector" else self.t(tid)

    def width(self, tid):
        ty = self.types[tid]
        return ty[2] if ty[0] == "Vector" else 1

    def size(self, tid):
        """bytes a type takes in a buffer"""
        ty = self.types[tid]
        k = ty[0]
        if k in ("Int", "Float"): return ty[1] // 8
        if k == "Bool": return 4
        if k == "Pointer": return 8
        if k == "Vector": return self.size(ty[1]) * ty[2]
        if k == "Array":
            st = self.decor.get(tid, {}).get(6)
            return (st[0] if st else self.size(ty[1])) * self._const_val(ty[2])
        if k == "Struct":
            md = self.mdecor.get(tid, {})
            return max((md.get(i, {}).get(35, [0])[0] + self.size(m) for i, m in enumerate(ty[1:])), default=0)
        raise Unsupported("size of %s" % k)

    def _const_val(self, cid):
        name, rt, a = self.consts[cid]
        if name == "Constant": return a[0]
        if name == "ConstantNull": return 0
        raise Unsupported("a constant array length")

    # ---- values -------------------------------------------------------------------------------------------------------------------------------
    def const(self, cid):
        name, rt, a = self.consts[cid]
        ty = self.types[rt]
        if name == "ConstantTrue": return "true"
        if name == "ConstantFalse": return "false"
        if name in ("ConstantNull", "Undef"):
            if ty[0] == "Struct": return "S%d(%s)" % (rt, ", ".join(self.zero(m) for m in ty[1:]))
            return self.zero(rt)
        if name == "ConstantComposite": return "%s(%s)" % (self.t(rt), ", ".join(self.v(x) for x in a))
        if ty[0] == "Float":
            if ty[1] == 16: return flit(struct.unpack("<I", struct.pack("<f", float(struct.unpack("<e", struct.pack("<H", a[0] & 0xffff))[0])))[0])
            if ty[1] == 64: raise Unsupported("doubles")
            return flit(a[0])
        if ty[0] == "Int":
            v = a[0] & 0xffffffff      # (a 64-bit one: its low half, see the header)
            if ty[1] == 16: v &= 0xffff
            if not ty[2]: return "%du" % v
            if ty[1] == 16 and v >= 0x8000: v -= 0x10000
            elif v >= 0x80000000: v -= 1 << 32
            return str(v) if v != -2147483648 else "int(0x80000000u)"
        raise Unsupported("a constant of %s" % ty[0])

    def zero_any(self, tid):
        """a zero of any value type (a struct's: each member's)"""
        ty = self.types[tid]
        if ty[0] == "Struct":
            self.used_structs.add(tid)
            return "S%d(%s)" % (tid, ", ".join(self.zero_any(m) for m in ty[1:]))
        if ty[0] == "Array": return "%s[%d](%s)" % (self.t(ty[1]), self._const_val(ty[2]), ", ".join([self.zero_any(ty[1])] * self._const_val(ty[2])))
        return self.zero(tid)

    def zero(self, tid):
        s = self.t(tid)
        z = {"float": "0.0", "int": "0", "uint": "0u", "bool": "false"}[self.scalar(tid)]
        return z if s in ("float", "int", "uint", "bool") else "%s(%s)" % (s, z)

    def v(self, i):
        """a value's expression"""
        if i in self.consts: return self.const(i)
        if i in self.vals: return self.vals[i]
        return "t%d" % i

    def cast(self, i, want):
        """value i as GLSL type `want` (same bits for int <-> uint)"""
        have = self.t(self.typeof[i])
        e = self.v(i)
        return e if have == want else "%s(%s)" % (want, e)

    def as_kind(self, i, kind):
        """value i with its components as int / uint / float (bits kept for int <-> uint)"""
        tid = self.typeof[i]
        n = self.width(tid)
        want = kind if n == 1 else {"int": "ivec", "uint": "uvec", "float": "vec"}[kind] + str(n)
        return self.cast(i, want)

    # ---- the resources ------------------------------------------------------------------------------------------------------------------------
    def resources(self):
        P = self.p
        self.res, decls, lay = {}, [], {"buffers": [], "samplers": [], "inputs": [], "outputs": []}
        blocks = {}
        for gid, (ptr, sc) in self.globals.items():
            pointee = self.types[ptr][2]
            d = self.decor.get(gid, {})
            nm = self.names.get(gid, "")
            if sc == 12 and self.types[pointee][0] == "Array":
                # (a table of storage buffers, "ssbo_table0": the recomp's pages of the game's own memory, which a Goron's vertex program reads
                # and writes back through. There is no game memory here: as with its pointers, reads are 0 and writes are dropped)
                self.approx.add("game memory reads as 0")
                self.res[gid] = ("gm", pointee)
                self.tables.add(gid)
                continue
            if sc in (2, 12, 9):      # Uniform, StorageBuffer, PushConstant: a block read by byte offset
                b = d.get(33, [None])[0]
                key = ("push", 0) if sc == 9 else ("storage" if sc == 12 else "uniform", b)
                if key not in blocks:
                    arr = "%s%s%s" % (P, {"uniform": "b", "storage": "s", "push": "p"}[key[0]], "" if key[0] == "push" else b)
                    blocks[key] = arr
                    decls.append("layout(std140) uniform %s_ { uvec4 %s[%d]; uvec4 %s_pad; };" % (arr.upper(), arr, BLOCK_UVEC4, arr))
                    lay["buffers"].append({"kind": key[0], "binding": b, "name": nm, "block": arr.upper() + "_", "uvec4": BLOCK_UVEC4})
                self.res[gid] = ("buf", blocks[key], pointee, 0, [])
            elif sc == 0:      # UniformConstant: a texture
                ty = self.types[pointee]
                table = None
                if ty[0] in ("Array", "RuntimeArray"):      # (a table of textures: see TABLE)
                    table = self._const_val(ty[2]) if ty[0] == "Array" else TABLE
                    ty = self.types[ty[1]]
                if ty[0] == "SampledImage": ty = self.types[ty[1]]
                if ty[0] != "Image": raise Unsupported("a uniform of %s" % ty[0])
                sampled, dim, depth, arrayed, ms = ty[1], ty[2], ty[3], ty[4], ty[5]
                pre = {"float": "", "int": "i", "uint": "u"}[self.t(sampled)]
                base = {0: "1D", 1: "2D", 2: "3D", 3: "Cube"}.get(dim)
                if base is None or ms: raise Unsupported("a texture of dim %d" % dim)
                if base == "1D": raise Unsupported("1D textures")
                if arrayed and base not in ("2D",): raise Unsupported("arrays of %s textures" % base)
                kind = "%ssampler%s%s%s" % (pre, base, "Array" if arrayed else "", "Shadow" if depth == 1 else "")
                if depth == 1 and pre: raise Unsupported("integer shadow textures")
                b = d.get(33, [len(lay["samplers"])])[0]
                if table is not None:
                    names = []
                    for j in range(min(table, TABLE)):
                        nm2 = "%st%d_%d" % (P, b, j)
                        decls.append("uniform highp %s %s;" % (kind, nm2))
                        lay["samplers"].append({"binding": b, "uniform": nm2, "type": kind, "name": nm, "table": j})
                        names.append(nm2)
                    self.res[gid] = ("ttab", names, kind)
                    continue
                nm2 = "%st%d" % (P, b)
                decls.append("uniform highp %s %s;" % (kind, nm2))
                lay["samplers"].append({"binding": b, "uniform": nm2, "type": kind, "name": nm})
                self.res[gid] = ("tex", nm2, kind)
            elif sc in (1, 3):      # Input / Output
                if 11 in d:
                    bi = d[11][0]
                    if sc == 1:
                        if bi not in BUILTIN_IN: raise Unsupported("built-in input %d" % bi)
                        self.res[gid] = ("lv", BUILTIN_IN[bi], pointee, True)
                    elif bi in BUILTIN_OUT:
                        if bi == 22: raise Unsupported("a written depth")
                        self.res[gid] = ("lv", BUILTIN_OUT[bi], pointee, False)
                    else:      # (clip distances, layer, viewport: nothing in WebGL takes them)
                        dn = "sp_drop%d" % gid
                        decls.append("%s;" % self.decl_of(pointee, dn))
                        self.res[gid] = ("lv", dn, pointee, False)
                    continue
                pt = self.types[pointee]
                if pt[0] == "Struct": raise Unsupported("a block of inputs or outputs")
                loc = d.get(30, [None])[0]
                ts = self.t(pointee)
                flat = "flat " if self.scalar(pointee) in ("int", "uint") else ""
                if sc == 1 and self.stage == "vertex": nm2 = "attr%d" % loc; decls.append("layout(location = %d) in highp %s %s;" % (loc, ts, nm2))
                elif sc == 3 and self.stage == "fragment": nm2 = "frag%d" % loc; decls.append("layout(location = %d) out highp %s %s;" % (loc, ts, nm2))
                else:
                    nm2 = "vary%d" % loc
                    decls.append("%s%s highp %s %s;" % (flat, "in" if sc == 1 else "out", ts, nm2))
                lay["inputs" if sc == 1 else "outputs"].append({"location": loc, "type": ts, "name": nm, "glsl": nm2})
                self.res[gid] = ("lv", nm2, pointee, sc == 1)
            elif sc == 6:      # Private
                nm2 = "pv%d" % gid
                decls.append("%s;" % self.decl_of(pointee, nm2))
                self.res[gid] = ("lv", nm2, pointee, False)
            elif sc == 4:      # Workgroup (compute only)
                raise Unsupported("shared memory")
            else:
                raise Unsupported("storage class %d" % sc)
        return decls, lay

    def decl_of(self, tid, name):
        ty = self.types[tid]
        if ty[0] == "Array": return "%s %s[%d]" % (self.t(ty[1]), name, self._const_val(ty[2]))
        return "%s %s" % (self.t(tid), name)

    # ---- pointers -----------------------------------------------------------------------------------------------------------------------------
    def chain(self, base, idx):
        """a pointer: ("buf", array, pointee, const bytes, [dynamic byte terms]) or ("lv", expression, pointee, read only)"""
        p = self.ptr(base)
        if p[0] == "gm":      # (into the game's memory: only the type is followed, every read of it is 0)
            ty = p[1]
            for i in idx:
                tt = self.types[ty]
                ty = tt[1 + self._const_val(i)] if tt[0] == "Struct" else tt[1]
            return ("gm", ty)
        if p[0] == "buf":
            _, arr, ty, off, dyn = p
            dyn = list(dyn)
            for i in idx:
                tt = self.types[ty]
                if tt[0] == "Struct":
                    m = self._const_val(i)
                    off += self.mdecor.get(ty, {}).get(m, {}).get(35, [0])[0]
                    ty = tt[1 + m]
                elif tt[0] in ("Array", "RuntimeArray"):
                    st = self.decor.get(ty, {}).get(6, [None])[0] or self.size(tt[1])
                    if i in self.consts: off += st * self._const_val(i)
                    else: dyn.append("%s * %d" % (self.as_kind(i, "int"), st))
                    ty = tt[1]
                elif tt[0] == "Vector":
                    cs = self.size(tt[1])
                    if i in self.consts: off += cs * self._const_val(i)
                    else: dyn.append("%s * %d" % (self.as_kind(i, "int"), cs))
                    ty = tt[1]
                else: raise Unsupported("a chain into %s" % tt[0])
            return ("buf", arr, ty, off, dyn)
        if p[0] == "lv":
            _, e, ty, ro = p
            for i in idx:
                tt = self.types[ty]
                if tt[0] == "Vector" and i in self.consts: e = "%s.%s" % (e, "xyzw"[self._const_val(i)])
                elif tt[0] in ("Vector", "Array"): e = "%s[%s]" % (e, self.as_kind(i, "int"))
                elif tt[0] == "Struct": e = "%s.m%d" % (e, self._const_val(i))
                else: raise Unsupported("a chain into %s" % tt[0])
                ty = tt[1 + (self._const_val(i) if tt[0] == "Struct" else 0)]
            return ("lv", e, ty, ro)
        raise Unsupported("a chain into a texture")

    def ptr(self, i):
        if i in self.res: return self.res[i]
        if i in self.ptrs: return self.ptrs[i]
        raise Unsupported("an unknown pointer %d" % i)

    def word(self, arr, off, dyn):
        """the uint at byte `off` + dynamic terms of a block"""
        if not dyn:
            w = off // 4
            if w >= BLOCK_UVEC4 * 4: return "0u"
            return "%s[%d].%s" % (arr, w >> 2, "xyzw"[w & 3])
        self.helpers.add("rd_" + arr)
        return "rd_%s((%s + %d) >> 2)" % (arr, " + ".join(dyn), off)

    def load(self, p, rt):
        if p[0] == "lv": return p[1]
        if p[0] == "gm": self.approx.add("game memory reads as 0"); return self.zero_any(rt)
        _, arr, ty, off, dyn = p
        tt = self.types[ty]
        if tt[0] == "Vector":
            cs = self.size(tt[1])
            parts = [self._load_scalar(arr, off + k * cs, dyn, tt[1]) for k in range(tt[2])]
            return "%s(%s)" % (self.t(ty), ", ".join(parts))
        if tt[0] in ("Int", "Float", "Bool"): return self._load_scalar(arr, off, dyn, ty)
        raise Unsupported("loading %s from a buffer" % tt[0])

    def _load_scalar(self, arr, off, dyn, ty):
        tt = self.types[ty]
        if tt[1] != 32 and tt[0] != "Bool" and not (tt[0] == "Int" and tt[1] == 64):      # (a 64-bit one: its low word)
            if tt[1] == 16:
                wd = self.word(arr, off & ~3, dyn)
                sh = (off & 2) * 8
                if dyn: raise Unsupported("16-bit reads at a moving place")
                raw = "((%s >> %du) & 0xffffu)" % (wd, sh)
                if tt[0] == "Float": return "unpackHalf2x16(%s).x" % raw
                return raw if not tt[2] else "(int(%s << 16u) >> 16)" % raw
            raise Unsupported("%d-bit reads" % tt[1])
        wd = self.word(arr, off, dyn)
        if tt[0] == "Float": return "uintBitsToFloat(%s)" % wd
        if tt[0] == "Bool": return "(%s != 0u)" % wd
        return wd if not tt[2] else "int(%s)" % wd

    # ---- statements ---------------------------------------------------------------------------------------------------------------------------
    def emit_all(self):
        self.tables = set()      # (the globals that are tables of the game's memory pages: resources() fills it)
        decls, lay = self.resources()
        # A function that walks those pages (the recomp's "read / write the game's memory at this address": 16 pages tried in turn, ~490
        # lines) is not written out: with no game memory here a read is 0 and a write does nothing, so a call to it is just that. A Goron's
        # vertex program calls them 72 times; the browser's compiler put every call in line and did not finish in two minutes (2026-11-18).
        self.memfuncs = {f["id"] for f in self.funcs if f["id"] != self.entry and
                         any(x in self.tables for b in f["blocks"] for (_n, _rt, _rid, a) in b["insts"] for x in a if isinstance(x, int))}
        structs = []
        for tid, ty in self.types.items():
            if ty[0] == "Struct" and not any(self.types.get(p, ("",))[0] == "Pointer" and self.types[p][2] == tid for p in self.types) or False:
                pass
        out_funcs, protos = [], []
        main = None
        self.ptrs, self.vals, self.typeof = {}, {}, {}
        for gid in self.globals: pass
        for f in self.funcs:
            for pid, pt in f["params"]: self.typeof[pid] = pt
            for b in f["blocks"]:
                for (name, rt, rid, a) in b["phis"] + b["insts"]:
                    if rid is not None and rt is not None: self.typeof[rid] = rt
        for cid, (n, rt, a) in self.consts.items(): self.typeof[cid] = rt
        used_structs = set()
        for f in self.funcs:
            if f["id"] in self.memfuncs: continue
            body = self.function(f, used_structs)
            if f["id"] == self.entry: main = body
            else:
                out_funcs.append(body)
                protos.append(body[0].rstrip(" {") + ";")
        for tid in sorted(used_structs):
            ty = self.types[tid]
            structs.append("struct S%d { %s };" % (tid, " ".join("%s m%d;" % (self.t(m), k) for k, m in enumerate(ty[1:]))))
        helpers = []
        want = set(self.helpers)
        for h in list(want): want.update(NEEDS.get(h, []))
        for h in sorted(want, key=lambda h: (h not in NEEDS.get("sp_findSMsb", []) and h != "sp_findUMsb", h)):
            if h.startswith("rd_"):
                arr = h[3:]
                # (the component picked by hand: a vector indexed by a moving number made Chrome's Direct3D back end define its own helper twice and fail)
                helpers.append("uint %s(int w) { w = clamp(w, 0, %d); uvec4 v = %s[w >> 2]; int c = w & 3; return c == 0 ? v.x : c == 1 ? v.y : c == 2 ? v.z : v.w; }" % (h, BLOCK_UVEC4 * 4 - 1, arr))
            else: helpers.append(HELPERS[h])
        if getattr(self, "capped", False): decls.append("uniform int sp_loop_cap;"); lay["loopCap"] = "sp_loop_cap"
        src = ["precision highp float;", "precision highp int;"] + structs + decls + helpers + protos
        for fb in out_funcs: src += fb
        src += main
        lay["approx"] = sorted(self.approx)
        return "\n".join(src) + "\n", lay

    def function(self, f, used_structs):
        self.lines, self.ind = [], 1
        self.blocks = {b["id"]: b for b in f["blocks"]}
        self.is_main = f["id"] == self.entry
        self.used_structs = used_structs
        rt = self.t(f["rt"])
        params = []
        for pid, pt in f["params"]:
            ty = self.types[pt]
            if ty[0] == "Pointer":
                self.ptrs[pid] = ("lv", "a%d" % pid, ty[2], False)
                params.append("inout %s" % self.decl_of(ty[2], "a%d" % pid))
            else:
                self.vals[pid] = "a%d" % pid
                params.append("%s a%d" % (self.t(pt), pid))
        head = "%s %s(%s) {" % ("void" if self.is_main else rt, "main" if self.is_main else "fn%d" % f["id"], ", ".join(params))
        locals_ = []
        for (name, vrt, rid, a) in f["vars"]:
            pt = self.types[vrt][2]
            locals_.append("    %s%s;" % (self.decl_of(pt, "l%d" % rid), " = %s" % self.v(a[1]) if len(a) > 1 else ""))
            self.ptrs[rid] = ("lv", "l%d" % rid, pt, False)
        # every value gets one variable, declared at the top (structured code may use a value outside the braces it was made in)
        decl = {}
        for b in f["blocks"]:
            for (name, vrt, rid, a) in b["phis"] + b["insts"]:
                if rid is None or vrt is None: continue
                ty = self.types[vrt]
                if ty[0] in ("Pointer", "SampledImage", "Image", "Void"): continue
                if ty[0] == "Struct":
                    used_structs.add(vrt)
                decl.setdefault(self.t(vrt), []).append("t%d" % rid)
        self.loops = []
        self.seq(f["blocks"][0]["id"], None, first=True)
        dl = ["    %s %s;" % (k, ", ".join(v[i:i + 24])) for k, v in decl.items() for i in range(0, len(v), 24)]
        if self.is_main and not self.lines or self.is_main and not self.lines[-1].strip().startswith(("return", "/*POST*/")): self.lines.append("    /*POST*/")
        return [head] + prune(locals_ + dl + self.lines) + ["}"]

    def w(self, s):
        self.lines.append("    " * self.ind + s)

    def phi_moves(self, frm, to):
        b = self.blocks.get(to)
        if not b or not b["phis"]: return
        moves = []
        for (name, rt, rid, a) in b["phis"]:
            for k in range(0, len(a), 2):
                if a[k + 1] == frm: moves.append((rid, a[k]))
        targets = {r for r, _ in moves}
        clash = any(src in targets for _, src in moves)
        if clash:
            for r, s in moves: self.w("%s sp_tmp%d = %s;" % (self.t(self.typeof[r]), r, self.v(s)))
            for r, s in moves: self.w("t%d = sp_tmp%d;" % (r, r))
            self.w("// (swap)")
            # (the temporaries are scoped by the braces around: wrap)
            k = len(moves) * 2 + 1
            self.lines[-k:] = ["    " * self.ind + "{"] + ["    " + l for l in self.lines[-k:-1]] + ["    " * self.ind + "}"]
        else:
            for r, s in moves: self.w("t%d = %s;" % (r, self.v(s)))

    def jump(self, frm, to, stop):
        """go from block `frm` to block `to` inside a region that ends at `stop`"""
        self.phi_moves(frm, to)
        if to == stop: return
        if self.loops:
            hdr, merge, cont = self.loops[-1]
            if to == merge: self.w("break;"); return
            if to == cont or to == hdr:
                cb = self.blocks[cont]
                if to == cont and cont != hdr:
                    if cb["insts"] or cb["merge"] or cb["term"][0] != "Branch" or cb["term"][3][0] != hdr:
                        raise Unsupported("a continue with work in it")
                    self.phi_moves(cont, hdr)
                self.w("continue;")
                return
            for (h, m, c) in self.loops[:-1]:
                if to in (m, c, h): raise Unsupported("a jump out of two loops")
        self.seq(to, stop)

    def seq(self, b, stop, first=False):
        while first or b != stop:
            first = False
            blk = self.blocks[b]
            if blk["loop"] and (not self.loops or self.loops[-1][0] != b):
                merge, cont = blk["loop"]
                self.w("for (int sp_n%d = 0; sp_n%d < sp_loop_cap; sp_n%d++) {" % ((len(self.loops),) * 3))      # (capped: see the header)
                self.capped = True
                self.ind += 1
                self.loops.append((b, merge, cont))
                self.body(blk, cont if cont != b else b, loop_head=True)
                if cont != b: self.seq(cont, b)
                self.loops.pop()
                self.ind -= 1
                self.w("}")
                b = merge
                if b == stop: return
                continue
            nxt = self.body(blk, stop)
            if nxt is None: return
            b = nxt

    def body(self, blk, stop, loop_head=False):
        """a block's statements and its way out; returns the next block to go on with in this region, or None when it has gone on itself"""
        for inst in blk["insts"]: self.inst(inst)
        name, rt, rid, a = blk["term"]
        b = blk["id"]
        if name == "Branch":
            to = a[0]
            if loop_head:
                self.jump(b, to, stop)
                return None
            self.phi_moves(b, to)
            if to == stop: return None
            if self.loops:
                hdr, merge, cont = self.loops[-1]
                if to in (merge, cont, hdr):
                    self.lines.pop() if False else None
                    self._jump_out(b, to)
                    return None
            return to
        if name == "BranchConditional":
            c, T, F = self.v(a[0]), a[1], a[2]
            merge = blk["merge"]
            if merge is not None and not loop_head:
                self.w("if (%s) {" % c); self.ind += 1
                self.jump(b, T, merge)
                self.ind -= 1; self.w("} else {"); self.ind += 1
                self.jump(b, F, merge)
                self.ind -= 1; self.w("}")
                self._tidy_else()
                if merge == stop: return None
                if self.loops and merge in self.loops[-1]:
                    self._jump_out(None, merge)
                    return None
                return merge
            self.w("if (%s) {" % c); self.ind += 1
            self.jump(b, T, stop)
            self.ind -= 1; self.w("} else {"); self.ind += 1
            self.jump(b, F, stop)
            self.ind -= 1; self.w("}")
            self._tidy_else()
            return None
        if name == "Return":
            if self.is_main: self.w("/*POST*/")
            self.w("return;")
            return None
        if name == "ReturnValue":
            self.w("return %s;" % self.v(a[0]))
            return None
        if name in ("Kill", "TerminateInvocation"):
            self.w("discard;")
            return None
        if name == "Unreachable":
            return None
        raise Unsupported(name)

    def _jump_out(self, frm, to):
        hdr, merge, cont = self.loops[-1]
        if to == merge: self.w("break;"); return
        if to == cont and cont != hdr:
            cb = self.blocks[cont]
            if cb["insts"] or cb["merge"] or cb["term"][0] != "Branch" or cb["term"][3][0] != hdr:
                raise Unsupported("a continue with work in it")
            self.phi_moves(cont, hdr)
        self.w("continue;")

    def _tidy_else(self):
        L = self.lines
        if L[-2].strip() == "} else {": L[-2:] = [L[-1]]

    # ---- one instruction ----------------------------------------------------------------------------------------------------------------------
    def set(self, rid, e):
        self.w("t%d = %s;" % (rid, e))

    def inst(self, inst):
        name, rt, rid, a = inst
        v = self.v
        if name in ("Line", "NoLine", "SelectionMerge", "LoopMerge", "ControlBarrier", "MemoryBarrier"): return
        if name == "DemoteToHelperInvocation": self.w("discard;"); return      # (no value: before the value types below)
        if name == "AccessChain":
            if a[0] in self.res and self.res[a[0]][0] == "ttab":      # (one of a table's textures, by a number: see TABLE)
                _, names, kind = self.res[a[0]]
                ix = "spti%d" % rid
                self.w("uint %s = %s;" % (ix, self.as_kind(a[1], "uint")))
                self.ptrs[rid] = ("tsel", "@tsel%d" % rid)
                self.tsel["@tsel%d" % rid] = (names, kind, ix)
                return
            self.ptrs[rid] = self.chain(a[0], a[1:]); return
        if name == "Load":
            if a[0] in self.res and self.res[a[0]][0] == "tex": self.vals[rid] = self.res[a[0]][1]; return
            if a[0] in self.ptrs and self.ptrs[a[0]][0] == "tsel": self.vals[rid] = self.ptrs[a[0]][1]; return
            p = self.ptr(a[0])
            if p[0] == "tex": self.vals[rid] = p[1]; return
            self.set(rid, self.load(p, rt)); return
        if name == "Store":
            p = self.ptr(a[0])
            if p[0] == "gm": return      # (into the game's memory: there is none here)
            if p[0] == "buf": self.approx.add("storage writes dropped"); return      # (a note the program leaves in a storage buffer for a later pass: no later pass here)
            if p[0] != "lv": raise Unsupported("writing to %s" % p[0])
            if p[3]: raise Unsupported("writing to an input")
            self.w("%s = %s;" % (p[1], v(a[1]))); return
        if name in ("Image", "CopyObject", "CopyLogical"):
            if a[0] in self.vals and not a[0] in self.typeof: self.vals[rid] = self.vals[a[0]]; return
            if name == "Image": self.vals[rid] = self.vals[a[0]]; return
            self.set(rid, v(a[0])); return
        if name in ("ConvertUToPtr", "Bitcast") and self.types[rt][0] == "Pointer":
            if self.types[rt][1] != 5349: raise Unsupported("a pointer of storage class %d" % self.types[rt][1])
            self.ptrs[rid] = ("gm", self.types[rt][2]); return      # (into the game's memory: see the header)
        T = self.t(rt) if self.types[rt][0] not in ("Struct",) else None
        n = self.width(rt) if T else 1
        S = self.scalar(rt) if T else None
        def bin_int(op):
            return "%s %s %s" % (self.cast(a[0], T), op, self.cast(a[1], T))
        if name in ("FAdd", "FSub", "FMul", "FDiv"):
            self.set(rid, "%s %s %s" % (v(a[0]), {"FAdd": "+", "FSub": "-", "FMul": "*", "FDiv": "/"}[name], v(a[1]))); return
        if name == "VectorTimesScalar": self.set(rid, "%s * %s" % (v(a[0]), v(a[1]))); return
        if name == "FNegate": self.set(rid, "-%s" % v(a[0])); return
        if name == "FMod": self.set(rid, "mod(%s, %s)" % (v(a[0]), v(a[1]))); return
        if name == "FRem": self.set(rid, "%s - %s * trunc(%s / %s)" % (v(a[0]), v(a[1]), v(a[0]), v(a[1]))); return
        if name in ("IAdd", "ISub", "IMul"): self.set(rid, bin_int({"IAdd": "+", "ISub": "-", "IMul": "*"}[name])); return
        if name in ("BitwiseAnd", "BitwiseOr", "BitwiseXor"): self.set(rid, bin_int({"BitwiseAnd": "&", "BitwiseOr": "|", "BitwiseXor": "^"}[name])); return
        if name in ("SDiv", "SMod", "SRem"):
            iT = "int" if n == 1 else "ivec%d" % n
            op = "/" if name == "SDiv" else "%"
            self.set(rid, "%s(%s %s %s)" % (T, self.as_kind(a[0], "int"), op, self.as_kind(a[1], "int"))); return
        if name in ("UDiv", "UMod"):
            self.set(rid, "%s(%s %s %s)" % (T, self.as_kind(a[0], "uint"), "/" if name == "UDiv" else "%", self.as_kind(a[1], "uint"))); return
        if name == "Not": self.set(rid, "~%s" % self.cast(a[0], T)); return
        if name == "SNegate": self.set(rid, "%s(-%s)" % (T, self.as_kind(a[0], "int"))); return
        if name == "ShiftLeftLogical": self.set(rid, "%s << %s" % (self.cast(a[0], T), self.as_kind(a[1], "uint"))); return
        if name == "ShiftRightLogical": self.set(rid, "%s(%s >> %s)" % (T, self.as_kind(a[0], "uint"), self.as_kind(a[1], "uint"))); return
        if name == "ShiftRightArithmetic": self.set(rid, "%s(%s >> %s)" % (T, self.as_kind(a[0], "int"), self.as_kind(a[1], "uint"))); return
        CMP = {"FOrdEqual": ("==", "equal", None), "FOrdNotEqual": ("!=", "notEqual", None), "FOrdLessThan": ("<", "lessThan", None),
               "FOrdGreaterThan": (">", "greaterThan", None), "FOrdLessThanEqual": ("<=", "lessThanEqual", None),
               "FOrdGreaterThanEqual": (">=", "greaterThanEqual", None),
               "FUnordEqual": ("==", "equal", "u"), "FUnordNotEqual": ("==", "equal", "n"), "FUnordLessThan": (">=", "greaterThanEqual", "n"),
               "FUnordGreaterThan": ("<=", "lessThanEqual", "n"), "FUnordLessThanEqual": (">", "greaterThan", "n"),
               "FUnordGreaterThanEqual": ("<", "lessThan", "n"),
               "IEqual": ("==", "equal", "u32"), "INotEqual": ("!=", "notEqual", "u32"), "ULessThan": ("<", "lessThan", "u32"),
               "UGreaterThan": (">", "greaterThan", "u32"), "ULessThanEqual": ("<=", "lessThanEqual", "u32"),
               "UGreaterThanEqual": (">=", "greaterThanEqual", "u32"), "SLessThan": ("<", "lessThan", "i32"), "SGreaterThan": (">", "greaterThan", "i32"),
               "SLessThanEqual": ("<=", "lessThanEqual", "i32"), "SGreaterThanEqual": (">=", "greaterThanEqual", "i32"),
               "LogicalEqual": ("==", "equal", None), "LogicalNotEqual": ("!=", "notEqual", None)}
        if name in CMP:
            op, fn, how = CMP[name]
            x, y = v(a[0]), v(a[1])
            if how == "u32": x, y = self.as_kind(a[0], "uint"), self.as_kind(a[1], "uint")
            elif how == "i32": x, y = self.as_kind(a[0], "int"), self.as_kind(a[1], "int")
            if how == "u" and n == 1: self.set(rid, "(%s == %s || isnan(%s) || isnan(%s))" % (x, y, x, y)); return
            if how == "u": self.set(rid, "equal(%s, %s)" % (x, y)); return
            e = "%s %s %s" % (x, op, y) if n == 1 else "%s(%s, %s)" % (fn, x, y)
            if how == "n": e = "!(%s)" % e if n == 1 else "not(%s)" % e
            self.set(rid, e); return
        if name in ("LogicalAnd", "LogicalOr"):
            op = "&&" if name == "LogicalAnd" else "||"
            if n == 1: self.set(rid, "%s %s %s" % (v(a[0]), op, v(a[1])))
            else: self.set(rid, "%s(%s)" % (T, ", ".join("%s.%s %s %s.%s" % (v(a[0]), c, op, v(a[1]), c) for c in "xyzw"[:n])))
            return
        if name == "LogicalNot": self.set(rid, ("!%s" if n == 1 else "not(%s)") % v(a[0])); return
        if name == "Any": self.set(rid, "any(%s)" % v(a[0])); return
        if name == "All": self.set(rid, "all(%s)" % v(a[0])); return
        if name == "IsNan": self.set(rid, "isnan(%s)" % v(a[0])); return
        if name == "IsInf": self.set(rid, "isinf(%s)" % v(a[0])); return
        if name == "Select":
            cw = self.width(self.typeof[a[0]]) if a[0] in self.typeof else 1
            if cw == 1: self.set(rid, "%s ? %s : %s" % (v(a[0]), v(a[1]), v(a[2])))
            else: self.set(rid, "%s(%s)" % (T, ", ".join("%s.%s ? %s.%s : %s.%s" % (v(a[0]), c, v(a[1]), c, v(a[2]), c) for c in "xyzw"[:n])))
            return
        if name == "Bitcast":
            st = self.typeof[a[0]]
            if self.types[st][0] == "Pointer": self.set(rid, self.zero(rt)); return
            fk, tk = self.scalar(st), S
            bits = lambda t: self.types[self.types[t][1] if self.types[t][0] == "Vector" else t][1]
            if self.width(st) == 2 and n == 1 and bits(rt) == 64: self.set(rid, "%s(%s.x)" % (T, v(a[0]))); return      # (two words as one 64-bit number: its low word)
            if self.width(st) == 1 and n == 2 and bits(st) == 64: self.set(rid, "%s(%s, 0u)" % (T, self.as_kind(a[0], "uint") if S == "uint" else v(a[0]))); return
            if self.width(st) != n:
                # (two 16-bit halves in one 32-bit word, the only width change these programs make: a half-float pair or a 16-bit int pair)
                if self.width(st) == 1 and n == 2 and bits(rt) == 16:
                    x = self.as_kind(a[0], "uint")
                    if tk == "float": self.set(rid, "unpackHalf2x16(%s)" % x)
                    else: self.set(rid, "%s(%s & 0xffffu, %s >> 16u)" % (T, x, x))
                    return
                if self.width(st) == 2 and n == 1 and bits(st) == 16:
                    x = v(a[0])
                    e = "packHalf2x16(%s)" % x if fk == "float" else "(uint(%s.x) & 0xffffu) | (uint(%s.y) << 16u)" % (x, x)
                    self.set(rid, e if tk == "uint" else "%s(%s)" % ("int" if tk == "int" else "uintBitsToFloat", e))
                    return
                raise Unsupported("a bitcast between widths")
            x = v(a[0])
            if fk == tk: self.set(rid, x)
            elif fk == "float": self.set(rid, "%s(floatBitsToUint(%s))" % (T, x) if tk == "int" and False else ("floatBitsToInt(%s)" if tk == "int" else "floatBitsToUint(%s)") % x)
            elif tk == "float": self.set(rid, ("intBitsToFloat(%s)" if fk == "int" else "uintBitsToFloat(%s)") % x)
            else: self.set(rid, "%s(%s)" % (T, x))
            return
        if name == "ConvertFToS": self.set(rid, "%s(%s)" % (T, v(a[0]))); return
        if name == "ConvertFToU":
            self.set(rid, "%s(max(%s, %s))" % (T, v(a[0]), "0.0" if n == 1 else "vec%d(0.0)" % n)); return
        if name == "ConvertSToF": self.set(rid, "%s(%s)" % (T, self.as_kind(a[0], "int"))); return
        if name == "ConvertUToF": self.set(rid, "%s(%s)" % (T, self.as_kind(a[0], "uint"))); return
        if name in ("UConvert", "SConvert", "FConvert"):
            st = self.types[self.typeof[a[0]]]
            tt = self.types[rt] if self.types[rt][0] != "Vector" else self.types[self.types[rt][1]]
            ft = st if st[0] != "Vector" else self.types[st[1]]
            x = self.cast(a[0], T)
            if name == "UConvert" and tt[1] == 16 and ft[1] == 32: x = "(%s & %s)" % (x, "0xffffu" if S == "uint" else "0xffff")
            if name == "SConvert" and tt[1] == 16 and ft[1] == 32: x = "((%s << 16) >> 16)" % self.as_kind(a[0], "int"); x = "%s(%s)" % (T, x)
            self.set(rid, x); return
        if name == "CompositeConstruct":
            if self.types[rt][0] == "Struct": self.used_structs.add(rt)
            self.set(rid, "%s(%s)" % (T or "S%d" % rt, ", ".join(v(x) for x in a))); return
        if name == "CompositeExtract":
            base = self.types[self.typeof[a[0]]]
            e = v(a[0])
            for k in a[1:]:
                e = "%s.%s" % (e, "xyzw"[k]) if base[0] == "Vector" else "%s.m%d" % (e, k)
                base = self.types[base[1] if base[0] == "Vector" else base[1 + k]] if base[0] in ("Vector", "Struct") else base
            self.set(rid, e); return
        if name == "CompositeInsert":
            if len(a) != 3: raise Unsupported("a deep insert")
            self.set(rid, v(a[1]))
            self.w("t%d.%s = %s;" % (rid, "xyzw"[a[2]] if self.types[rt][0] == "Vector" else "m%d" % a[2], v(a[0]))); return
        if name == "VectorExtractDynamic":
            nv = self.width(self.typeof[a[0]])
            self.w("{ int sp_c = %s; t%d = %s; }" % (self.as_kind(a[1], "int"), rid, " : ".join("sp_c == %d ? %s.%s" % (k, v(a[0]), "xyzw"[k]) for k in range(nv - 1)) + " : %s.%s" % (v(a[0]), "xyzw"[nv - 1])))
            return
        if name == "VectorInsertDynamic":
            self.set(rid, v(a[0])); self.w("t%d[%s] = %s;" % (rid, self.as_kind(a[2], "int"), v(a[1]))); return
        if name == "VectorShuffle":
            n0 = self.width(self.typeof[a[0]])
            parts = []
            for c in a[2:]:
                if c == 0xffffffff: parts.append(self.zero(self.types[rt][1]))
                elif c < n0: parts.append("%s.%s" % (v(a[0]), "xyzw"[c]) if n0 > 1 else v(a[0]))
                else:
                    n1 = self.width(self.typeof[a[1]])
                    parts.append("%s.%s" % (v(a[1]), "xyzw"[c - n0]) if n1 > 1 else v(a[1]))
            self.set(rid, "%s(%s)" % (T, ", ".join(parts))); return
        if name == "Dot": self.set(rid, "dot(%s, %s)" % (v(a[0]), v(a[1]))); return
        if name in ("DPdx", "DPdxFine", "DPdxCoarse"): self.set(rid, "dFdx(%s)" % v(a[0])); return
        if name in ("DPdy", "DPdyFine", "DPdyCoarse"): self.set(rid, "dFdy(%s)" % v(a[0])); return
        if name in ("Fwidth", "FwidthFine"): self.set(rid, "fwidth(%s)" % v(a[0])); return
        if name in ("IAddCarry", "ISubBorrow", "UMulExtended", "SMulExtended"):
            self.used_structs.add(rt)
            x, y = self.as_kind(a[0], "uint"), self.as_kind(a[1], "uint")
            if self.width(self.typeof[a[0]]) != 1: raise Unsupported("a vector carry")
            if name == "IAddCarry": self.w("t%d.m0 = %s + %s; t%d.m1 = t%d.m0 < %s ? 1u : 0u;" % (rid, x, y, rid, rid, x))
            elif name == "ISubBorrow": self.w("t%d.m0 = %s - %s; t%d.m1 = %s < %s ? 1u : 0u;" % (rid, x, y, rid, x, y))
            else: raise Unsupported(name)
            return
        if name == "BitFieldUExtract":
            if n != 1: raise Unsupported("a vector bit field")
            self.helpers.add("sp_bfeU")
            self.set(rid, "%s(sp_bfeU(%s, %s, %s))" % (T, self.as_kind(a[0], "uint"), self.as_kind(a[1], "int"), self.as_kind(a[2], "int"))); return
        if name == "BitFieldSExtract":
            if n != 1: raise Unsupported("a vector bit field")
            self.helpers.add("sp_bfeS")
            self.set(rid, "%s(sp_bfeS(%s, %s, %s))" % (T, self.as_kind(a[0], "int"), self.as_kind(a[1], "int"), self.as_kind(a[2], "int"))); return
        if name == "BitFieldInsert":
            if n != 1: raise Unsupported("a vector bit field")
            self.helpers.add("sp_bfi")
            self.set(rid, "%s(sp_bfi(%s, %s, %s, %s))" % (T, self.as_kind(a[0], "uint"), self.as_kind(a[1], "uint"), self.as_kind(a[2], "int"), self.as_kind(a[3], "int"))); return
        if name == "BitCount":
            if n != 1: raise Unsupported("a vector bit count")
            self.helpers.add("sp_bitCount"); self.set(rid, "%s(sp_bitCount(%s))" % (T, self.as_kind(a[0], "uint"))); return
        if name == "BitReverse":
            if n != 1: raise Unsupported("a vector bit reverse")
            self.helpers.add("sp_bitReverse"); self.set(rid, "%s(sp_bitReverse(%s))" % (T, self.as_kind(a[0], "uint"))); return
        if name == "ExtInst":
            if a[1] not in EXT: raise Unsupported("GLSL.std.450 %d" % a[1])
            fn, how = EXT[a[1]]
            args = a[2:]
            if fn == "FMA": self.set(rid, "%s * %s + %s" % (v(args[0]), v(args[1]), v(args[2]))); return
            if fn.startswith("sp_"):
                if self.width(rt) != 1 and fn not in ("sp_unpackUnorm4x8", "sp_unpackSnorm4x8"): raise Unsupported("a vector " + fn)
                self.helpers.add(fn)
            if how == "f": xs = [v(x) for x in args]
            else: xs = [self.as_kind(x, "int" if how == "i" else "uint") if x in self.typeof and self.scalar(self.typeof[x]) in ("int", "uint") else v(x) for x in args]
            if fn == "ldexp": pass
            self.set(rid, "%s(%s(%s))" % (T, fn, ", ".join(xs)) if how in ("i", "u") and S in ("int", "uint") else "%s(%s)" % (fn, ", ".join(xs))); return
        if name.startswith("ImageSample") or name in ("ImageFetch", "ImageGather"):
            self.sample(name, rt, rid, a); return
        if name in ("ImageQuerySizeLod", "ImageQuerySize"):
            s = v(a[0])
            lod = self.as_kind(a[1], "int") if name == "ImageQuerySizeLod" else "0"
            e = self.picked(s, lambda x: "%s(textureSize(%s, %s))" % (T, x, lod))
            self.set(rid, e); return
        if name == "ImageQueryLevels": self.set(rid, "%s(1)" % T); self.approx.add("texture levels"); return
        if name == "ImageQueryLod": self.set(rid, "vec2(0.0)"); self.approx.add("texture lod queries"); return
        if name == "ArrayLength":
            st = self.types[self.types[self.typeof.get(a[0], 0)][2]] if a[0] in self.typeof else None
            p = self.ptr(a[0])
            if p[0] == "gm": self.set(rid, "0u"); return      # (a page of the game's memory: there is none here, so its length is 0)
            ty = p[2]
            arr_t = self.types[ty][1 + a[1]]
            stride = self.decor.get(arr_t, {}).get(6, [None])[0] or self.size(self.types[arr_t][1])
            mo = self.mdecor.get(ty, {}).get(a[1], {}).get(35, [0])[0]
            self.set(rid, "%du" % ((BLOCK_UVEC4 * 16 - mo) // stride)); return
        if name.startswith("GroupNonUniform") or name == "SubgroupBallotKHR":
            self.approx.add("subgroups as one lane")
            if name in ("GroupNonUniformAny", "GroupNonUniformAll"): self.set(rid, v(a[1])); return
            if name == "GroupNonUniformAllEqual": self.set(rid, "true"); return
            if name == "GroupNonUniformElect": self.set(rid, "true"); return
            if name == "GroupNonUniformBallot": self.set(rid, "uvec4(%s ? 1u : 0u, 0u, 0u, 0u)" % v(a[1])); return
            if name == "SubgroupBallotKHR": self.set(rid, "uvec4(%s ? 1u : 0u, 0u, 0u, 0u)" % v(a[0])); return
            if name in ("GroupNonUniformBroadcast", "GroupNonUniformShuffle", "GroupNonUniformBroadcastFirst"): self.set(rid, v(a[1])); return
            raise Unsupported(name)
        if name == "FunctionCall":
            if a[0] in self.memfuncs:      # (a walk of the game's memory pages: see emit_all)
                if self.types[rt][0] != "Void": self.set(rid, self.zero_any(rt))
                return
            args = []
            for x in a[1:]:
                if x in self.ptrs or x in self.res:
                    p = self.ptr(x)
                    if p[0] != "lv": raise Unsupported("passing a buffer or the game's memory to a function")
                    args.append(p[1])
                else: args.append(v(x))
            call = "fn%d(%s)" % (a[0], ", ".join(args))
            if self.types[rt][0] == "Void": self.w(call + ";")
            else: self.set(rid, call)
            return
        if name == "ConvertPtrToU": self.set(rid, self.zero(rt)); return
        if name in ("Ordered", "Unordered"):
            e = "!isnan(%s) && !isnan(%s)" % (v(a[0]), v(a[1]))
            self.set(rid, e if name == "Ordered" else "!(%s)" % e); return
        raise Unsupported(name)

    def picked(self, s, make):
        """make(texture) for a plain texture; for one of a table's (TABLE) a choice of make(each) by its number, the last for any past them"""
        if s not in self.tsel: return make(s)
        names, _, ix = self.tsel[s]
        e = make(names[-1])
        for j in range(len(names) - 2, -1, -1): e = "(%s == %du ? %s : %s)" % (ix, j, make(names[j]), e)
        return e

    def sample(self, name, rt, rid, a):
        s0 = self.v(a[0])
        if s0 in self.tsel:      # (one of a table's: each of its textures sampled the same way, the one its number names chosen)
            got, real = [], self.set
            self.set = lambda r, e: got.append(e)
            try:
                for nm in self.tsel[s0][0]: self.sample_one(name, rt, a, nm, self.tsel[s0][1])
            finally:
                self.set = real
            names, _, ix = self.tsel[s0]
            e = got[-1]
            for j in range(len(names) - 2, -1, -1): e = "(%s == %du ? %s : %s)" % (ix, j, got[j], e)
            self.set(rid, e); return
        self.sample_one(name, rt, a, s0, self.sampler_kind(s0), rid)

    def sample_one(self, name, rt, a, s, kind, rid=None):
        coord = self.v(a[1])
        dref = None
        k = 2
        if "Dref" in name: dref, k = self.v(a[2]), 3
        elif name == "ImageGather": k = 3      # (its component goes before the operands)
        mask = a[k] if len(a) > k else 0
        ops = list(a[k + 1:])
        bias = lod = grad = coff = None
        if mask & 1: bias = self.v(ops.pop(0))
        if mask & 2: lod = self.v(ops.pop(0))
        if mask & 4: grad = (self.v(ops.pop(0)), self.v(ops.pop(0)))
        if mask & 8: coff = self.const(ops.pop(0))
        if mask & 0x10: raise Unsupported("a texture offset that moves")
        if mask & 0x20: raise Unsupported("gather offsets")
        if mask & 0x80: ops.pop(0); self.approx.add("min lod")
        if mask & ~0xbf: raise Unsupported("image operands %x" % mask)
        cw = self.width(self.typeof[a[1]]) if a[1] in self.typeof else 2
        need = {"sampler2D": 2, "sampler3D": 3, "samplerCube": 3, "sampler2DArray": 3, "sampler2DShadow": 2, "samplerCubeShadow": 3,
                "sampler2DArrayShadow": 3}.get(kind.lstrip("iu"), 2)
        if name == "ImageFetch":
            c = self.as_kind(a[1], "int")
            l = "0"
            if mask & 2: l = lod if lod is not None else "0"
            self.set(rid, "texelFetch(%s, %s, %s)" % (s, c, l if l == "0" else "int(%s)" % l)); return
        if cw > need and dref is None: coord = "%s.%s" % (coord, "xyzw"[:need])
        if name == "ImageGather":
            comp = self.const(a[2])
            self.approx.add("gathers as one sample")
            self.set(rid, "vec4(texture(%s, %s).%s)" % (s, coord, "xyzw"[int(str(comp).rstrip("u"))])); return
        if dref is not None:
            if kind == "sampler2DShadow": coord = "vec3(%s, %s)" % (coord if cw == 2 else coord + ".xy", dref)
            elif kind in ("samplerCubeShadow", "sampler2DArrayShadow"): coord = "vec4(%s, %s)" % (coord if cw == 3 else coord + ".xyz", dref)
            else: raise Unsupported("a depth compare on %s" % kind)
        T = self.t(rt)
        if lod is not None:
            if kind == "sampler2DArrayShadow" or kind == "samplerCubeShadow":
                z = "vec2(0.0)" if kind == "sampler2DArrayShadow" else "vec3(0.0)"
                e = "textureGrad(%s, %s, %s, %s)" % (s, coord, z, z)
                if coff: e = "textureGradOffset(%s, %s, %s, %s, %s)" % (s, coord, z, z, coff)
            elif coff: e = "textureLodOffset(%s, %s, %s, %s)" % (s, coord, lod, coff)
            else: e = "textureLod(%s, %s, %s)" % (s, coord, lod)
        elif grad is not None:
            e = "textureGrad%s(%s, %s, %s, %s%s)" % ("Offset" if coff else "", s, coord, grad[0], grad[1], ", " + coff if coff else "")
        else:
            e = "texture%s(%s, %s%s%s)" % ("Offset" if coff else "", s, coord, ", " + coff if coff else "", ", " + bias if bias else "")
        if dref is None and T not in ("vec4", "ivec4", "uvec4"): e = "%s(%s)" % (T, e)
        self.set(rid, e)

    def sampler_kind(self, s):
        for r in self.res.values():
            if r[0] == "tex" and r[1] == s: return r[2]
        raise Unsupported("an unknown texture")


def translate(words, stage):
    """one stage of a program: SPIR-V words -> {"source", "layout"} (raises Unsupported)"""
    tr = Translator(words, stage)
    src, lay = tr.emit_all()
    return {"source": src, "layout": lay}
