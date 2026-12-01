"""Message files (`MsgStdBn`, version 3) inside `Mals/<Lang>.Product.110.sarc.zs`: a byte-exact reader and writer.

Every .msbt in the 16 language archives has only LBL1 and TXT2, text in UTF-8 (encoding byte 0), each message ending
in one 0 byte. Layout: 0x20 header; each section is a 0x10 header (magic, u32 size, 8 zero bytes), the data, then
0xAB padding to 16.
- LBL1: u32 bucket count, (u32 count, u32 offset) per bucket, then the labels bucket by bucket (u8 length, name,
  u32 message index), within a bucket in index order. bucket = hash % buckets, hash = h * 0x492 + byte (u32).
  The bucket count is the smallest prime above half the number of labels (true for all 8640 files).
- TXT2: u32 count, u32 offsets (from the section data start), the messages in index order.
- Control tags inside the text: byte 0x0E, u16 group, u16 type, u16 data size, data. Seen groups: 0 (ruby, font,
  colour...), 1, 2 (inserted variables: u16 length + name + ...), 3, 4 (type 0: the speaker's face/body animation,
  data = u16 length + name + a 0 byte), 5 (pauses: type 0/1/2), 201 (grammar, European languages).

A message is a list of parts: `str` (text) and `Tag(group, type, data)`. `to_markup`/`from_markup` convert to and
from a readable string: `{anim:LaughS}`, `{pause:1}`, `{g.t}` / `{g.t:hexdata}` for other tags, `{{` and `}}` for
literal braces.
"""
import re
import struct
from dataclasses import dataclass

MAGIC = b"MsgStdBn"


@dataclass(frozen=True)
class Tag:
    group: int
    type: int
    data: bytes = b""


def anim(name):
    """the face/animation tag the game puts at the start of a line (group 4, type 0)"""
    e = name.encode()
    return Tag(4, 0, struct.pack("<H", len(e)) + e + b"\0")


def pause(kind=1):
    """a pause tag (group 5); the game uses types 0, 1 and 2 (presumably short, medium, long)"""
    return Tag(5, kind)


def label_hash(label, buckets):
    h = 0
    for c in label.encode(): h = (h * 0x492 + c) & 0xFFFFFFFF
    return h % buckets


def bucket_count(n):
    """the bucket count the game's files use for n labels: the smallest prime p with 2p > n"""
    p = n // 2 + 1
    while p < 2 or any(p % k == 0 for k in range(2, int(p ** 0.5) + 1)): p += 1
    return p


class Msbt:
    """messages: dict label -> list of parts, in message-index order"""

    def __init__(self, messages=None, buckets=None):
        self.messages = dict(messages or {})
        self.buckets = buckets      # None: the game's rule (bucket_count)

    def text(self, label):
        """a message as markup"""
        return to_markup(self.messages[label])

    def set_text(self, label, markup):
        self.messages[label] = from_markup(markup)

    def plain(self, label):
        """a message's text without tags"""
        return "".join(p for p in self.messages[label] if isinstance(p, str))


# --- text --------------------------------------------------------------------------------------------------------

def parse_text(raw):
    """bytes of one message (without its final 0) -> parts"""
    parts, i, run = [], 0, bytearray()
    while i < len(raw):
        c = raw[i]
        if c == 0x0E:
            if run: parts.append(run.decode("utf-8", "surrogateescape")); run = bytearray()
            g, t, n = struct.unpack_from("<HHH", raw, i + 1)
            parts.append(Tag(g, t, bytes(raw[i + 7:i + 7 + n])))
            i += 7 + n
        else:
            run.append(c)
            i += 1
    if run: parts.append(run.decode("utf-8", "surrogateescape"))
    return parts


def build_text(parts):
    out = bytearray()
    for p in parts:
        if isinstance(p, str):
            e = p.encode("utf-8", "surrogateescape")
            if b"\0" in e or b"\x0e" in e: raise ValueError("text contains a 0 or 0x0E byte")
            out += e
        else:
            out += struct.pack("<BHHH", 0x0E, p.group, p.type, len(p.data)) + p.data
    return bytes(out) + b"\0"


def to_markup(parts):
    out = []
    for p in parts:
        if isinstance(p, str):
            out.append(p.replace("{", "{{").replace("}", "}}"))
            continue
        d = p.data
        if (p.group, p.type) == (4, 0) and len(d) >= 3 and d[-1] == 0 and struct.unpack_from("<H", d)[0] == len(d) - 3:
            try:
                name = d[2:-1].decode()
                if anim(name) == p and not set(name) & set("{}"):
                    out.append("{anim:%s}" % name); continue
            except UnicodeDecodeError: pass
        if p.group == 5 and not d:
            out.append("{pause:%d}" % p.type); continue
        out.append("{%d.%d%s}" % (p.group, p.type, ":" + d.hex() if d else ""))
    return "".join(out)


_TOKEN = re.compile(r"\{\{|\}\}|\{([^{}]*)\}|[^{}]+|[{}]")


def from_markup(s):
    parts, buf = [], []
    for m in _TOKEN.finditer(s):
        tok = m.group(0)
        if tok in ("{{", "}}"): buf.append(tok[0]); continue
        if m.group(1) is None:
            if tok in "{}": raise ValueError("unmatched %r in %r (write {{ or }})" % (tok, s))
            buf.append(tok); continue
        if buf: parts.append("".join(buf)); buf = []
        body = m.group(1)
        if body.startswith("anim:"): parts.append(anim(body[5:])); continue
        if body.startswith("pause:"): parts.append(pause(int(body[6:]))); continue
        mm = re.fullmatch(r"(\d+)\.(\d+)(?::([0-9a-fA-F]*))?", body)
        if not mm: raise ValueError("unknown tag {%s}" % body)
        parts.append(Tag(int(mm.group(1)), int(mm.group(2)), bytes.fromhex(mm.group(3) or "")))
    if buf: parts.append("".join(buf))
    return parts


# --- file --------------------------------------------------------------------------------------------------------

def read(data):
    """bytes -> Msbt"""
    if data[:8] != MAGIC: raise ValueError("not an MSBT file")
    if data[8:10] != b"\xff\xfe": raise ValueError("big-endian MSBT")
    enc, ver, nsec = data[0xC], data[0xD], struct.unpack_from("<H", data, 0xE)[0]
    if enc != 0 or ver != 3: raise ValueError("MSBT encoding %d version %d (only UTF-8 v3 is handled)" % (enc, ver))
    p, secs = 0x20, {}
    for _ in range(nsec):
        sz = struct.unpack_from("<I", data, p + 4)[0]
        secs[data[p:p + 4]] = data[p + 0x10:p + 0x10 + sz]
        p = (p + 0x10 + sz + 15) & ~15
    if set(secs) != {b"LBL1", b"TXT2"}: raise ValueError("MSBT sections %s" % sorted(secs))
    lb = secs[b"LBL1"]
    nb = struct.unpack_from("<I", lb, 0)[0]
    labels = {}
    for b in range(nb):
        c, o = struct.unpack_from("<II", lb, 4 + 8 * b)
        for _ in range(c):
            n = lb[o]
            labels[struct.unpack_from("<I", lb, o + 1 + n)[0]] = lb[o + 1:o + 1 + n].decode()
            o += 1 + n + 4
    tx = secs[b"TXT2"]
    nt = struct.unpack_from("<I", tx, 0)[0]
    offs = list(struct.unpack_from("<%dI" % nt, tx, 4)) + [len(tx)]
    if sorted(labels) != list(range(nt)): raise ValueError("labels do not cover the messages 1:1")
    msgs = {}
    for i in range(nt):
        raw = tx[offs[i]:offs[i + 1]]
        if not raw.endswith(b"\0"): raise ValueError("message %d not 0-terminated" % i)
        msgs[labels[i]] = parse_text(raw[:-1])
    return Msbt(msgs, None if nb == bucket_count(len(msgs)) else nb)


def _section(magic, body):
    out = magic + struct.pack("<I", len(body)) + bytes(8) + body
    return out + b"\xab" * (-len(out) % 16)


def write(m):
    """Msbt -> bytes"""
    labels = list(m.messages)
    nb = m.buckets or bucket_count(len(labels))
    buckets = [[] for _ in range(nb)]
    for i, lab in enumerate(labels):
        if not 0 < len(lab.encode()) < 256: raise ValueError("label length: %r" % lab)
        buckets[label_hash(lab, nb)].append((i, lab))
    head, body = bytearray(struct.pack("<I", nb)), bytearray()
    base = 4 + 8 * nb
    for b in buckets:
        head += struct.pack("<II", len(b), base + len(body))
        for i, lab in b:
            e = lab.encode()
            body += bytes([len(e)]) + e + struct.pack("<I", i)
    lbl1 = bytes(head + body)
    texts = [build_text(m.messages[lab]) for lab in labels]
    offs, o = [], 4 + 4 * len(texts)
    for t in texts: offs.append(o); o += len(t)
    txt2 = struct.pack("<I%dI" % len(texts), len(texts), *offs) + b"".join(texts)
    out = bytearray(MAGIC + b"\xff\xfe" + struct.pack("<HBBHH", 0, 0, 3, 2, 0) + bytes(14))
    out += _section(b"LBL1", lbl1) + _section(b"TXT2", txt2)
    struct.pack_into("<I", out, 0x12, len(out))
    return bytes(out)


def new(messages):
    """a new Msbt from {label: markup string or list of parts}"""
    return Msbt({k: (from_markup(v) if isinstance(v, str) else list(v)) for k, v in messages.items()})


# --- language archives -------------------------------------------------------------------------------------------

LANGUAGES = ["CNzh", "EUde", "EUen", "EUes", "EUfr", "EUit", "EUnl", "EUpl", "EUru", "JPja", "KRko", "TWzh",
             "USen", "USes", "USfr", "USpt"]


def mals_path(lang): return "Mals/%s.Product.110.sarc.zs" % lang


def add_to_languages(game, files, out_dir, languages=None, replace=False):
    """Add message files to every language's Mals archive and write the archives (compressed as the game's are) to
    `out_dir/Mals/`. `files` maps an archive path such as 'EventFlowMsg/MyNpc.msbt' to bytes (the same for every
    language) or to {lang: bytes} (languages missing from the dict get the 'USen' entry, else the first one).
    Reads from `game` (oot.files.Game); never writes into romfs. Returns the paths written."""
    import os
    from .files import sarc_read, sarc_write
    written = []
    os.makedirs(os.path.join(out_dir, "Mals"), exist_ok=True)
    for lang in languages or LANGUAGES:
        raw, did = game.read(mals_path(lang))
        arc = sarc_read(raw)
        for name, data in files.items():
            if isinstance(data, dict): data = data.get(lang) or data.get("USen") or next(iter(data.values()))
            if name in arc and not replace: raise ValueError("%s already in %s (pass replace=True)" % (name, lang))
            arc[name] = data
        path = os.path.join(out_dir, mals_path(lang).replace("/", os.sep))
        with open(path, "wb") as f: f.write(game.compress(sarc_write(arc), did))
        written.append(path)
    return written


# --- sign text (Round 2: the user edits a sign's text) ----------------------------------------------------------
#
# How a sign shows its text (read from the game's files, placed sign proven in game by experiments\maker_m1.py test 9; an existing sign renamed: built, not yet read):
# - A readable sign's pack has GameParameter/SignboardParam: ReadableOnlyFront (EventSetting SignboardCheck_OnlyFront,
#   entry Talk_ReadableOnlyFront) or ReadableFromBothSide (SignboardCheck, entry Talk). Both run the flow
#   EventFlow/SignboardWood, whose talk is `EventTalkWithInstanceNameLabel` with MstxtName "SignboardWood": the message
#   is EventFlowMsg/SignboardWood.msbt, label = the placement's `Name`. The back of a front-only sign says Common_001.
# - So one sign gets its own text by getting a Name of its own and a message under that label. The game's Names are
#   shared (a child and an adult copy, or several posts with one text: ZoraDomain_00 is on 3 posts), so changing an
#   existing label's text would change every sign that uses it; renaming the one sign changes only that sign.
# - 16 Obj_SignBoard_A_01 placements start another event instead (Dynamic EventNameFromInstanceParam with
#   IsUseEventNameInstanceParam true: Goron City's secret holes, the grave-digging minigame, Lon Lon, the Lost Woods
#   stage); `sign_changes` turns that off, so the sign reads its own label like any other (that loses the event).
# - Obj_GerudoValley_HangingSign_A_01 (the kit's hanging sign) is scenery: no SignboardParam, no event, no text.

SIGN_FILE = "EventFlowMsg/SignboardWood.msbt"
SIGN_TYPES = (   # every placed type whose sign event is SignboardCheck_OnlyFront or SignboardCheck (all of the game's)
    "Obj_SignBoard_A_01", "Obj_GuidePost_A_01", "Obj_GuidePost_A_02", "Obj_Kokiri_Signboard_A_01",
    "Obj_Zora_GuidePost_A_01", "Obj_Zora_GuidePost_A_02", "Obj_Zora_SignBoard_A_01", "Obj_DeathMtTrail_Signboard_A_01",
    "Obj_DeathMtCrater_Signboard_A_01", "Obj_HrlField_StoneSignBoard_A_01", "Obj_HrlField_StoneSignBoard_A_02",
    "Obj_Shop_SignBoard_A_01", "Obj_Shop_SignBoard_A_02", "Obj_HrlCity_SignBoard_A_01", "Land_Kakariko_ShopSign_A_02",
    "Land_LonLon_DoorSign_A_01", "Land_HrlCity_ShopSign_A_01")
# PIECES THAT ARE NOT SIGNS BUT SPEAK WHEN CHECKED (a design decision, 2026-11-15). In the game
# each names a scene of its own (Dynamic `IsUseEventNameInstanceParam` true, `EventNameFromInstanceParam` ShadowTemple_FloortSign_Check_02 / ShadowTemple_WallSign_Check:
# one scene per plaque, each a fixed message). Given the SIGN's scene instead (`SignboardCheck`: flow SignboardWood, entry Talk, whose talk shows the message labelled by
# the placement's own Name), the piece shows the words written for it, as a sign does. That the sign's scene runs from a piece that is not a sign: not seen in the game.
CHECK_TYPES = ("Obj_Well_Monument_A_03_B", "Obj_ShadowTemple_AreaStart_A_01")
CHECK_EVENT = "SignboardCheck"
PAGE_BREAK = Tag(0, 4)   # ({0.4} in markup: the game's 99 sign messages use it between pages)
# The limits. From the game's 99 sign messages (USen; EUde and JPja agree): at most 3 lines on a page (46 messages have
# 1, 54 have 2, 17 have 3), at most 6 pages, lines up to 60 characters (proportional font: the 60 are mostly spaces;
# real text lines are up to about 50). Not measured in game: only a 2-line and a 1-line page were read (test 9).
SIGN_LIMITS = {"lines": 3, "pages": 6, "line_chars": 50, "chars": 600}


def sign_label(hash_):
    """the message label (and the placement Name) of the sign with this Hash (int or "0x..."): unique per sign"""
    h = int(hash_, 16) if isinstance(hash_, str) else int(hash_)
    return "MkSign_%016x" % h


def sign_pages(text):
    """the editor's text -> pages of lines. `text` is a list of pages, or one string where a blank line starts a new
    page ("\\n" is a new line); trailing spaces and empty pages are dropped"""
    if isinstance(text, str):
        text = text.replace("\r\n", "\n").replace("\r", "\n").strip("\n")
        pages = re.split(r"\n[ \t]*\n+", text) if text else []
    else:
        pages = [str(p) for p in text]
    out = []
    for p in pages:
        lines = [l.rstrip() for l in p.strip("\n").split("\n")]
        if any(lines): out.append(lines)
    return out


def sign_problems(text):
    """[{"level", "code", "message"}] for a sign's text (level "error": refused; "warning": built, may not fit)"""
    out = []

    def P(level, code, msg): out.append({"level": level, "code": code, "message": msg})
    pages = sign_pages(text)
    if not pages: P("error", "sign.empty", "the sign has no text")
    if len(pages) > SIGN_LIMITS["pages"]:
        P("warning", "sign.pages", "%d pages: the game's signs have at most %d" % (len(pages), SIGN_LIMITS["pages"]))
    total = sum(len(l) for p in pages for l in p)
    if total > SIGN_LIMITS["chars"]: P("error", "sign.long", "%d characters: at most %d" % (total, SIGN_LIMITS["chars"]))
    for i, p in enumerate(pages, 1):
        if len(p) > SIGN_LIMITS["lines"]:
            P("error", "sign.lines", "page %d has %d lines: a page holds %d" % (i, len(p), SIGN_LIMITS["lines"]))
        for j, l in enumerate(p, 1):
            if len(l) > SIGN_LIMITS["line_chars"]:
                P("warning", "sign.wide", "page %d line %d has %d characters: about %d fit on a line"
                  % (i, j, len(l), SIGN_LIMITS["line_chars"]))
            bad = sorted({c for c in l if ord(c) < 32 and c != "\t"})
            if bad: P("error", "sign.char", "page %d line %d: control characters %r" % (i, j, "".join(bad)))
    return out


def sign_parts(text):
    """a sign's text -> message parts (pages joined by the page-break tag, text taken literally: no markup)"""
    parts = []
    for i, p in enumerate(sign_pages(text)):
        if i: parts.append(PAGE_BREAK)
        parts.append("\n".join(p))
    return parts


def sign_changes(hash_, set_id, dynamic=None, cid="sign"):
    """the build.py changes that give one existing sign its own label: Name -> sign_label(hash). `dynamic` is the
    placement's Dynamic; when it starts another event (IsUseEventNameInstanceParam), that is turned off. For a sign
    the build adds, put "name": sign_label(<its hash>) in the add change instead (give the add a `hash`)."""
    h = "0x%016x" % (int(hash_, 16) if isinstance(hash_, str) else int(hash_))
    out = [{"id": cid + "_name", "set": set_id, "op": "set", "hash": h, "key": "Name", "value": sign_label(h), "in": ""}]
    if (dynamic or {}).get("IsUseEventNameInstanceParam"):
        out.append({"id": cid + "_event", "set": set_id, "op": "set", "hash": h, "key": "IsUseEventNameInstanceParam",
                    "value": False})
    return out


def sign_messages(game, signs, languages=None):
    """{label: text} -> {SIGN_FILE: {lang: bytes}}: each language's own SignboardWood.msbt with these labels added (or
    replaced), the same text in every language. Raises ValueError on an "error" problem. Pass the result to
    add_to_languages(game, files, <mod>/romfs, replace=True), together with any other message files the mod has (each
    call writes whole archives, so one call per mod)."""
    from .files import sarc_read
    for label, text in signs.items():
        errs = [p["message"] for p in sign_problems(text) if p["level"] == "error"]
        if errs: raise ValueError("sign %s: %s" % (label, "; ".join(errs)))
    out = {}
    for lang in languages or LANGUAGES:
        m = read(sarc_read(game.read(mals_path(lang))[0])[SIGN_FILE])
        for label, text in signs.items(): m.messages[label] = sign_parts(text)
        out[lang] = write(m)
    return {SIGN_FILE: out}


def write_signs(game, signs, romfs_dir, languages=None):
    """sign_messages written into every language's Mals archive under `romfs_dir` (a mod's romfs folder): the paths"""
    return add_to_languages(game, sign_messages(game, signs, languages), romfs_dir, languages, replace=True)
