"""THE GAME'S OWN SPEECH BOX, for the editor's preview (a design decision, 2026-11-15: the game's own speech boxes, to preview how the
text looks and flows and how many boxes it fills). Files only: how the game lays its text inside the window is not read (see below).

WHAT IS READ FROM THE GAME
  the window's art   `UI/Layout2Archive/Common.Product.100...bntx.zs`: one file of 878 pictures. The talk window's layout (`MessageDialog_00.buil` in the
                     .blarc beside it) names `MessageWindowCommonBase_00`, `...BaseSh_00` (its shadow), `...Deco_00` (its trim), each 1467 x 400, and the name
                     plate `MessageNameTextBg_00` (220 x 80); the sign's window is `MessageWindowSignboard*`. The window pictures are ONE channel (BC4): a shape,
                     which the layout colours. `picture(game, name)` gives a shape as white with the shape in the alpha, a coloured picture as it is.
  the font           `Font2/Scalable/*.bfotf.zs`: OpenType fonts, each 32-bit word XORed with 0xA6018502 after an 8-byte head (the first word of the body
                     then reads "OTTO"). `font(game, name)` gives the plain .otf. The game ships Clarimo UD PE (Light, Regular, DemiBold), Cetra Display Pro
                     and the Hylian glyph fonts; which one the talk window's text pane uses is in the layout file, which is not read: the preview uses
                     Clarimo UD PE Regular.
  how much fits      measured from the game's own 13,553 pages of people's talk (English): never more than 3 lines to a page; the longest line is 60
                     letters. `fit(game)` gives the longest lines, so the editor can measure them in the real font and call that width "full".
NOT READ: the layout file itself (`.buil`, a format of its own): the window's colours, the text pane's place and size inside it, the font's size. The preview
places the text by eye inside the real shape, and says so."""
import re
import struct

FONT_KEY = 0xA6018502
LAYOUT_PICTURES = "UI/Layout2Archive/Common.Product.100.Nin_Ounce_NVN2.bntx.zs"
FONTS = "Font2/Scalable/%s.Nin_Ounce_NVN2.bfotf.zs"
TALK_FONT = "ClarimoUDPE-Regular"
PICTURES = ("MessageWindowCommonBase_00", "MessageWindowCommonBaseSh_00", "MessageWindowCommonDeco_00", "MessageNameTextBg_00", "MessageNameTextBg_01",
            "MessageWindowSignboardBase_00", "MessageWindowSignboardBaseSh_00", "MessageWindowSignboardDeco_00",
            "MessageBtnBase_00", "MessageBtnBaseSh_00", "MessageBtnLine_00")
LINES = 3
_cache = {}


def font(game, name=TALK_FONT):
    """the game's font `name` as plain OpenType bytes"""
    if not re.fullmatch(r"[A-Za-z0-9_\-]+", name): raise KeyError(name)
    key = ("font", game.romfs, name)
    if key not in _cache:
        d = game.read(FONTS % name)[0]
        n = (len(d) - 8) // 4
        words = struct.unpack_from(">%dI" % n, d, 8)
        out = struct.pack(">%dI" % n, *[w ^ FONT_KEY for w in words]) + d[8 + 4 * n:]
        if out[:4] not in (b"OTTO", b"\x00\x01\x00\x00", b"true"): raise ValueError("not a font the editor can read")
        _cache[key] = out
    return _cache[key]


def _index(game):
    key = ("pictures", game.romfs)
    if key not in _cache:
        d = game.read(LAYOUT_PICTURES)[0]
        q = lambda o: struct.unpack_from("<Q", d, o)[0]
        at = {}
        for m in re.finditer(b"BRTI", d):
            i = m.start()
            p = q(i + 0x60)
            n = struct.unpack_from("<H", d, p)[0]
            at[d[p + 2:p + 2 + n].decode("latin1")] = i
        _cache[key] = (d, at)
    return _cache[key]


def picture(game, name, max_dim=1600):
    """(width, height, RGBA bytes) of one picture of the layout archive. A one-channel picture (a shape the layout colours) comes back white, its shape in the
    alpha, so the page can colour it"""
    import numpy as np
    from . import bntx
    d, at = _index(game)
    if name not in at: raise KeyError(name)
    w, h, px = bntx.decode(d, max_dim, 0, at=at[name])
    kind = bntx.info(d, at=at[name])["format"] >> 8
    if kind == 0x1D:      # (BC4: the value is the shape)
        a = np.frombuffer(px, np.uint8).reshape(h, w, 4)
        out = np.full((h, w, 4), 255, np.uint8)
        out[..., 3] = a[..., 0]
        px = out.tobytes()
    return w, h, px


def fit(game):
    """{"lines": 3, "longest": [the game's own longest lines of talk, longest first], "font": the font the preview uses}"""
    key = ("fit", game.romfs)
    if key not in _cache:
        from . import words
        rows = []
        for r in words.index(game):
            if not r["file"].startswith("EventFlowMsg/Npc_") or re.fullmatch(r"\d{4}", r["label"]): continue
            for page in r["text"].split("{0.4}"):
                if "{0.2:" in page or "{2." in page: continue      # (a page with another letter size, or a number filled in while playing: not a measure)
                for l in re.sub(r"\{[^}]*\}", "", page).split("\n"):
                    if l.strip(): rows.append(l.strip())
        rows = sorted(set(rows), key=lambda l: (-len(l), l))[:12]
        _cache[key] = {"lines": LINES, "longest": rows, "font": TALK_FONT}
    return _cache[key]
