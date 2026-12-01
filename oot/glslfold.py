"""A game program made smaller for the Model Viewer's studio, before the browser has to build it (a design decision, 2026-11-18: building the
full programs lagged even a fast PC, and must not overwhelm a modest laptop; the quality stays the same, only the load is saved).

A program the game compiled is written for everything a level can hold: a grid of lights, shadow maps, fog, projected textures, the game's
own memory. One is ~300 KB of text once oot/spvglsl.py has turned it into WebGL's language, and the browser builds every line. In the
viewer most of what it reads never changes, and is known here:
  - the material's own block (its parameters: which features are on, their strengths),
  - the blocks the viewer leaves at zero (the light lists, the game's memory pages, the driver's tables),
  - the pictures the studio has none of (the level's depth and shadow maps: one colour each),
  - the shape block (the part where it was made: no further movement).
fold() writes those numbers into the text and works the sums through: a value made only of known numbers becomes that number, an `if` on
a known answer keeps the branch taken and drops the other, and what is then read by nothing goes (spvglsl.prune). Nothing is guessed and
nothing is rounded differently on purpose: each step is the sum the program itself would do with the same inputs, in 32-bit floats. What
the viewer does change (the camera, the light card's light, the bones) is left exactly as it was.

    fold(source, known, zero, pictures) -> the smaller source
        known:    {array name: bytes | (bytes, [(first byte, bytes)])}   blocks whose bytes are fixed (reads of them become numbers), but
                  for the parts listed, which the viewer still writes (the camera, the light card's light)
        zero:     {array name}          blocks that are all zero
        pictures: {uniform: (type, value text)}   samplers answered by one value
Read only: works on the text it is given."""
import math
import re
import struct

import numpy as np

from . import spvglsl


class _No(Exception):
    """not a known number (or not safe to work out here)"""


_NUM = r"\d+\.\d*(?:[eE][-+]?\d+)?|\.\d+(?:[eE][-+]?\d+)?|\d+[eE][-+]?\d+|\d+u|\d+"
_TOKEN = re.compile(r"\s*(?:(" + _NUM + r")|([A-Za-z_]\w*)|(<<|>>|<=|>=|==|!=|&&|\|\||[-+*/%&|^~!<>?:(),.]))")
_IDENT = re.compile(r"(?<![\w.])[A-Za-z_]\w*")      # (a word: not the e of 1e-05, the u of 5u, nor the x of .x)
_VAR = re.compile(r"\bt\d+\b")
_SET = re.compile(r"^(\s*)(t\d+) = (.*);$")
_SETANY = re.compile(r"^\s*(t\d+)(?:\.[xyzw]+)? = ")
_IF = re.compile(r"^\s*if \((.*)\) \{$")
_DECL = re.compile(r"^\s*\w+ t\d+(?:, t\d+)*;$")
_M32 = 0xFFFFFFFF
_VECS = {"vec2": ("f", 2), "vec3": ("f", 3), "vec4": ("f", 4), "uvec2": ("u", 2), "uvec3": ("u", 3), "uvec4": ("u", 4),
         "ivec2": ("i", 2), "ivec3": ("i", 3), "ivec4": ("i", 4), "bvec2": ("b", 2), "bvec3": ("b", 3), "bvec4": ("b", 4)}


def _f(x):
    return float(np.float32(x))


def _i32(x):
    x &= _M32
    return x - (1 << 32) if x & 0x80000000 else x


def _num(v):
    if v[0] == "f": return v[1]
    if v[0] in "ui": return float(v[1])
    raise _No()


def _float1(fn):
    def call(a):
        if len(a) != 1 or a[0][0] != "f": raise _No()
        with np.errstate(all="ignore"): return ("f", _f(fn(np.float32(a[0][1]))))
    return call


def _cast(kind):
    def call(a):
        if len(a) != 1: raise _No()
        k, x = a[0][0], a[0][1]
        if kind == "f":
            if k == "f": return a[0]
            if k in "ui": return ("f", _f(x))
            if k == "b": return ("f", 1.0 if x else 0.0)
        if kind == "u":
            if k == "u": return a[0]
            if k == "i": return ("u", x & _M32)
            if k == "b": return ("u", 1 if x else 0)
            if k == "f" and math.isfinite(x) and 0 <= x < 4294967296.0: return ("u", int(x))
        if kind == "i":
            if k == "i": return a[0]
            if k == "u": return ("i", _i32(x))
            if k == "b": return ("i", 1 if x else 0)
            if k == "f" and math.isfinite(x) and -2147483648.0 <= x < 2147483648.0: return ("i", int(x))
        if kind == "b":
            if k == "b": return a[0]
            if k in "ui": return ("b", x != 0)
            if k == "f": return ("b", x != 0.0)
        raise _No()
    return call


def _minmax(pick):
    def call(a):
        if len(a) != 2 or a[0][0] != a[1][0] or a[0][0] not in "fui": raise _No()
        if a[0][0] == "f" and (math.isnan(a[0][1]) or math.isnan(a[1][1])): raise _No()
        return (a[0][0], pick(a[0][1], a[1][1]))
    return call


def _clamp(a):
    if len(a) != 3 or not (a[0][0] == a[1][0] == a[2][0]) or a[0][0] not in "fui": raise _No()
    if a[0][0] == "f" and any(math.isnan(x[1]) for x in a): raise _No()
    return (a[0][0], min(max(a[0][1], a[1][1]), a[2][1]))


def _bits(frm, to):
    def call(a):
        if len(a) != 1 or a[0][0] != frm: raise _No()
        x = a[0][1]
        if frm == "f": u = struct.unpack("<I", struct.pack("<f", x))[0]; return ("u", u) if to == "u" else ("i", _i32(u))
        return ("f", struct.unpack("<f", struct.pack("<I", x & _M32))[0])
    return call


def _vec(name):
    kind, n = _VECS[name]
    def call(a):
        parts = []
        for x in a:
            if x[0] == "v": parts += [(x[1], c) for c in x[2]]
            else: parts.append(x)
        if len(parts) == 1: parts = parts * n
        if len(parts) != n: raise _No()
        return ("v", kind, tuple(_cast(kind)([p])[1] for p in parts))
    return call


def _pow(a):
    if len(a) != 2 or a[0][0] != "f" or a[1][0] != "f" or a[0][1] <= 0: raise _No()
    with np.errstate(all="ignore"): return ("f", _f(np.power(np.float32(a[0][1]), np.float32(a[1][1]))))


def _mix(a):
    if len(a) != 3 or any(x[0] != "f" for x in a): raise _No()
    x, y, t = (np.float32(v[1]) for v in a)
    with np.errstate(all="ignore"): return ("f", _f(x * (np.float32(1) - t) + y * t))


_FUNCS = {
    "uintBitsToFloat": _bits("u", "f"), "intBitsToFloat": _bits("i", "f"), "floatBitsToUint": _bits("f", "u"), "floatBitsToInt": _bits("f", "i"),
    "float": _cast("f"), "uint": _cast("u"), "int": _cast("i"), "bool": _cast("b"),
    "abs": lambda a: (a[0][0], abs(a[0][1])) if len(a) == 1 and a[0][0] in "fi" else (_ for _ in ()).throw(_No()),
    "floor": _float1(np.floor), "ceil": _float1(np.ceil), "trunc": _float1(np.trunc), "sqrt": _float1(np.sqrt),
    "fract": _float1(lambda x: x - np.floor(x)), "inversesqrt": _float1(lambda x: np.float32(1) / np.sqrt(x)),
    "exp2": _float1(np.exp2), "exp": _float1(np.exp), "log2": _float1(np.log2), "log": _float1(np.log), "sin": _float1(np.sin), "cos": _float1(np.cos),
    "min": _minmax(min), "max": _minmax(max), "clamp": _clamp, "pow": _pow, "mix": _mix,
    "isnan": lambda a: ("b", math.isnan(a[0][1])) if len(a) == 1 and a[0][0] == "f" else (_ for _ in ()).throw(_No()),
    "isinf": lambda a: ("b", math.isinf(a[0][1])) if len(a) == 1 and a[0][0] == "f" else (_ for _ in ()).throw(_No()),
}
for _n in _VECS: _FUNCS[_n] = _vec(_n)
_WORDS = set(_FUNCS) | {"true", "false"}
_PREC = {"||": 2, "&&": 3, "|": 4, "^": 5, "&": 6, "==": 7, "!=": 7, "<": 8, ">": 8, "<=": 8, ">=": 8, "<<": 9, ">>": 9, "+": 10, "-": 10, "*": 11, "/": 11, "%": 11}


def _binary(op, a, b):
    if a[0] == "v" or b[0] == "v": raise _No()
    k = a[0]
    if op in ("&&", "||"):
        if k != "b" or b[0] != "b": raise _No()
        return ("b", (a[1] and b[1]) if op == "&&" else (a[1] or b[1]))
    if op in ("<<", ">>"):
        if k not in "ui" or b[0] not in "ui" or not 0 <= b[1] < 32: raise _No()
        if op == "<<": r = a[1] << b[1]
        else: r = a[1] >> b[1]      # (a uint's is logical; an int's, kept as a signed number here, arithmetic)
        return ("u", r & _M32) if k == "u" else ("i", _i32(r))
    if k != b[0]: raise _No()
    x, y = a[1], b[1]
    if op in ("==", "!=", "<", ">", "<=", ">="):
        if k == "f" and (math.isnan(x) or math.isnan(y)): raise _No()
        return ("b", {"==": x == y, "!=": x != y, "<": x < y, ">": x > y, "<=": x <= y, ">=": x >= y}[op])
    if k == "f":
        if op not in "+-*/": raise _No()
        with np.errstate(all="ignore"):
            p, q = np.float32(x), np.float32(y)
            r = p + q if op == "+" else p - q if op == "-" else p * q if op == "*" else p / q
        return ("f", float(r))
    if k in "ui":
        if op in "/%":
            if y == 0 or k == "i" and (x < 0 or y < 0): raise _No()
            r = x // y if op == "/" else x % y
        elif op == "+": r = x + y
        elif op == "-": r = x - y
        elif op == "*": r = x * y
        elif op == "&": r = x & y
        elif op == "|": r = x | y
        elif op == "^": r = x ^ y
        else: raise _No()
        return ("u", r & _M32) if k == "u" else ("i", _i32(r))
    if k == "b" and op == "^": return ("b", x != y)
    raise _No()


class _Parser:
    def __init__(self, text):
        self.toks, at = [], 0
        text = text.strip()
        while at < len(text):
            m = _TOKEN.match(text, at)
            if not m: raise _No()
            self.toks.append(m.groups())
            at = m.end()
        self.i = 0

    def peek(self):
        return self.toks[self.i] if self.i < len(self.toks) else (None, None, None)

    def op(self):
        return self.peek()[2]

    def take(self, want=None):
        t = self.peek()
        if want is not None and t[2] != want: raise _No()
        self.i += 1
        return t

    def whole(self):
        v = self.ternary()
        if self.i != len(self.toks): raise _No()
        return v

    def ternary(self):
        c = self.binary(2)
        if self.op() != "?": return c
        self.take()
        a = self.ternary(); self.take(":"); b = self.ternary()
        if c[0] != "b": raise _No()
        return a if c[1] else b

    def binary(self, least):
        left = self.unary()
        while True:
            op = self.op()
            p = _PREC.get(op)
            if p is None or p < least: return left
            self.take()
            left = _binary(op, left, self.binary(p + 1))

    def unary(self):
        op = self.op()
        if op == "-":
            self.take(); v = self.unary()
            if v[0] == "f": return ("f", -v[1])
            if v[0] == "i": return ("i", _i32(-v[1]))
            if v[0] == "u": return ("u", (-v[1]) & _M32)
            raise _No()
        if op == "+": self.take(); return self.unary()
        if op == "!":
            self.take(); v = self.unary()
            if v[0] != "b": raise _No()
            return ("b", not v[1])
        if op == "~":
            self.take(); v = self.unary()
            if v[0] == "u": return ("u", ~v[1] & _M32)
            if v[0] == "i": return ("i", _i32(~v[1]))
            raise _No()
        return self.postfix()

    def postfix(self):
        v = self.primary()
        while self.op() == ".":
            self.take()
            name = self.take()[1]
            if v[0] != "v" or not name or any(c not in "xyzw" for c in name) or any("xyzw".index(c) >= len(v[2]) for c in name): raise _No()
            picks = tuple(v[2]["xyzw".index(c)] for c in name)
            v = (v[1], picks[0]) if len(picks) == 1 else ("v", v[1], picks)
        return v

    def primary(self):
        num, word, op = self.take()
        if num is not None:
            if num.endswith("u"): return ("u", int(num[:-1]) & _M32)
            if num.isdigit(): return ("i", _i32(int(num)))
            return ("f", _f(float(num)))
        if op == "(":
            v = self.ternary(); self.take(")")
            return v
        if word == "true": return ("b", True)
        if word == "false": return ("b", False)
        if word in _FUNCS:
            self.take("(")
            args = []
            if self.op() != ")":
                args.append(self.ternary())
                while self.op() == ",": self.take(); args.append(self.ternary())
            self.take(")")
            return _FUNCS[word](args)
        raise _No()


def _one(kind, x):
    if kind == "f":
        if not math.isfinite(x): raise _No()
        s = repr(x)
        return "(%s)" % s if x < 0 or s.startswith("-") else s
    if kind == "u": return "%du" % x
    if kind == "i": return "(%d)" % x if x < 0 else "%d" % x
    return "true" if x else "false"


def _text(v):
    """a value as the program's own text for it"""
    if v[0] == "v":
        name = {"f": "vec", "u": "uvec", "i": "ivec", "b": "bvec"}[v[1]] + str(len(v[2]))
        return "%s(%s)" % (name, ", ".join(_one(v[1], c) for c in v[2]))
    return _one(v[0], v[1])


def worked(expr):
    """the text of what `expr` comes to, when it is made of known numbers alone; None otherwise"""
    for w in _IDENT.findall(expr):
        if w not in _WORDS: return None
    try: return _text(_Parser(expr).whole())
    except (_No, ValueError, OverflowError, ZeroDivisionError, IndexError): return None


def _split3(expr):
    """`c ? a : b` at the top level -> (c, a, b), or None"""
    depth, q = 0, -1
    for i, ch in enumerate(expr):
        if ch == "(": depth += 1
        elif ch == ")": depth -= 1
        elif depth == 0 and ch == "?" and q < 0: q = i
        elif depth == 0 and ch == ":" and q >= 0:
            return expr[:q].strip(), expr[q + 1:i].strip(), expr[i + 1:].strip()
    return None


def _calls(src, name):
    """(start, end) of each `name(...)` in src"""
    out = []
    for m in re.finditer(r"\b%s\(" % re.escape(name), src):
        i, depth = m.end() - 1, 0
        for i in range(m.end() - 1, len(src)):
            if src[i] == "(": depth += 1
            elif src[i] == ")":
                depth -= 1
                if depth == 0: break
        out.append((m.start(), i + 1))
    return out


_SIZE = {"sampler2D": "ivec2(1)", "sampler3D": "ivec3(1)", "samplerCube": "ivec2(1)", "sampler2DArray": "ivec3(1)", "sampler2DShadow": "ivec2(1)",
         "sampler2DArrayShadow": "ivec3(1)", "samplerCubeShadow": "ivec2(1)"}


def _pictures(src, pictures):
    """every read of a sampler that has one value, as that value (web/js/gameshade.js foldSampler does the same for the ones left to it)"""
    for uniform, (kind, value) in pictures.items():
        spans = []
        for m in re.finditer(r"\b(texture\w*|texelFetch\w*)\(\s*%s\b" % re.escape(uniform), src):
            i, depth = m.end(1), 0
            for i in range(m.end(1), len(src)):
                if src[i] == "(": depth += 1
                elif src[i] == ")":
                    depth -= 1
                    if depth == 0: break
            spans.append((m.start(), i + 1, _SIZE.get(kind, "ivec2(1)") if m.group(1) == "textureSize" else "1" if m.group(1) == "textureQueryLevels" else value))
        for a, b, v in reversed(spans): src = src[:a] + v + src[b:]
        src = re.sub(r"^uniform highp \w+ %s;\n" % re.escape(uniform), "", src, flags=re.M)
    return src


def _numbers(src, known, zero):
    """reads of the known blocks, as numbers"""
    for name, data in known.items():
        live = ()
        if isinstance(data, tuple): data, live = data      # ((bytes, [(first byte, bytes)]): the parts the viewer still writes are left as reads)
        def word(m, data=data, live=live):
            at = int(m.group(1)) * 16 + "xyzw".index(m.group(2)) * 4
            if any(a <= at < a + n for a, n in live): return m.group(0)
            return "%du" % (struct.unpack_from("<I", data, at)[0] if at + 4 <= len(data) else 0)
        src = re.sub(r"\b%s\[(\d+)\]\.([xyzw])" % re.escape(name), word, src)
    for name in zero:
        src = re.sub(r"\b%s\[\d+\]\.[xyzw]" % re.escape(name), "0u", src)
        for a, b in reversed(_calls(src, "rd_" + name)):
            if not src[max(0, a - 5):a].endswith("uint "): src = src[:a] + "0u" + src[b:]      # (not the helper's own definition)
    return src


def _through(lines):
    """one pass down a function's lines: known values carried forward, ifs on a known answer settled"""
    n = len(lines)
    defs = {}
    for l in lines:
        m = _SETANY.match(l)
        if m: defs[m.group(1)] = defs.get(m.group(1), 0) + 1
    # where each `if` has its else and its end
    ends, stack = {}, []
    for i, l in enumerate(lines):
        s = l.strip()
        if s == "} else {":
            if stack and stack[-1][0] == "if": stack[-1][2] = i
        elif s.startswith("}") and not s.endswith("{"):
            if s == "}" and stack:
                kind, at, mid = stack.pop()
                if kind == "if": ends[at] = (mid, i)
        elif s.endswith("{"):      # (an if, a loop, or a block's own "{" on a line; "{ ...; }" on one line opens nothing)
            stack.append(["if" if _IF.match(l) else "other", i, None])
    drop = bytearray(n)
    val = {}
    out = list(lines)
    sub = lambda text: _VAR.sub(lambda m: val.get(m.group(0), m.group(0)), text)
    changed = False

    def kill(a, b):
        for k in range(a, b):
            if drop[k]: continue
            drop[k] = 1
            m = _SETANY.match(lines[k])
            if m: defs[m.group(1)] -= 1

    for i in range(n):
        if drop[i]: continue
        l = lines[i]
        m = _IF.match(l)
        if m and i in ends:
            cond = sub(m.group(1))
            w = worked(cond)
            if w in ("true", "false"):
                mid, end = ends[i]
                drop[i] = drop[end] = 1
                if mid is not None: drop[mid] = 1
                if w == "true":
                    if mid is not None: kill(mid + 1, end)
                else: kill(i + 1, mid if mid is not None else end)
                changed = True
            elif cond != m.group(1): out[i] = l[:m.start(1)] + cond + l[m.end(1):]; changed = True
            continue
        m = _SET.match(l)
        if m:
            ind, var, expr = m.groups()
            e2 = sub(expr)
            if defs.get(var) == 1:
                three = _split3(e2) if "?" in e2 else None
                if three:
                    c = worked(three[0])
                    if c in ("true", "false"): e2 = three[1] if c == "true" else three[2]
                w = worked(e2)
                if w is not None: val[var] = w; e2 = w
                elif _VAR.fullmatch(e2) and defs.get(e2) == 1: val[var] = e2      # (a plain copy of a value made once: read the value itself)
            if e2 != expr: out[i] = "%s%s = %s;" % (ind, var, e2); changed = True
            continue
        if _DECL.match(l): continue
        l2 = sub(l)
        m2 = _SETANY.match(l)
        if m2 and l2 != l:      # (a part of a value set, `t5.x = ...`: its own name stays)
            head = l[:m2.end()]
            l2 = head + sub(l[m2.end():])
        if l2 != l: out[i] = l2; changed = True
    return [out[i] for i in range(n) if not drop[i]], changed


_BLOCK = re.compile(r"^layout\(std140\) uniform (\w+) \{ uvec4 (\w+)\[(\d+)\]; uvec4 \w+_pad; \};$", re.M)


def _blocks(src):
    """the blocks as small as what is left reads them: one nothing reads is not declared at all, one read only at fixed places is declared
    to the last of them (each is 4,095 rows as translated, 64 KB: the browser's compiler works through every one a program names)"""
    for m in list(_BLOCK.finditer(src)):
        name = m.group(2)
        helper = re.search(r"^uint rd_%s\(int w\) \{.*\}\n" % name, src, re.M)
        rest = src.replace(m.group(0), "")
        if helper: rest = rest.replace(helper.group(0), "")
        moving = re.search(r"\brd_%s\(" % name, rest) is not None
        if moving: continue
        rows = [int(x) for x in re.findall(r"\b%s\[(\d+)\]" % name, rest)]
        if helper: src = src.replace(helper.group(0), "")
        if not rows and not re.search(r"\b%s\b" % name, rest): src = src.replace(m.group(0) + "\n", "")
        elif rows and len(rows) == len(re.findall(r"\b%s\b" % name, rest)):
            src = src.replace(m.group(0), m.group(0).replace("%s[%s]" % (name, m.group(3)), "%s[%d]" % (name, max(rows) + 1)))
    return src


def fold(source, known=None, zero=(), pictures=None, rows=None):
    """rows: {array name: rows} the real length of a block (it is declared 4,095 rows whatever it holds): a block still read at a moving
    place is declared that long, no longer"""
    src = _pictures(source, pictures or {})
    src = _numbers(src, known or {}, zero)
    at = src.find("\nvoid main() {\n")
    if at < 0: return src
    head, body = src[:at + 1], src[at + 1:].rstrip("\n").split("\n")
    if not body or body[-1] != "}": return src
    lines = body[1:-1]
    for _ in range(6):
        lines, changed = _through(lines)
        if not changed: break
    lines = spvglsl.prune(lines)
    src = _blocks(head + "\n".join([body[0]] + lines + ["}"]) + "\n")
    for name, n in (rows or {}).items():
        m = re.search(r"uvec4 %s\[(\d+)\];" % re.escape(name), src)
        if not m or int(m.group(1)) <= n: continue
        src = src.replace(m.group(0), "uvec4 %s[%d];" % (name, n))
        src = re.sub(r"(uint rd_%s\(int w\) \{ w = clamp\(w, 0, )\d+" % re.escape(name), lambda k: k.group(1) + str(n * 4 - 1), src)
    return src
