"""The Model Viewer's "Game shaders" switch (oot/gameshaders.py does the work; nothing of the game ships: all of it is read from the player's own files).

    GET /api/gameshaders/status          -> {"ok": bool, "folder", "why"}: the chosen game folder has a recomp program cache (the switch shows only then)
    GET /api/gameshaders?type=<type>     -> oot.gameshaders.for_type: per material index of the type's model, the game's own program for it (GLSL
                                            ES 3.00 both stages, with what to feed them) or why not; {"ok": false, "why"} when there is no cache
    GET /api/gameshaders/tex?name=<texture>  -> PNG of the texture as the game's shader reads it: its channels as the GPU's view of it gives them
                                            (bntx swizzled: a normal map's X in R and Y in G, taken from where the file keeps Y; no Z made up), up to
                                            1024 px; header X-Srgb: 1 when the game reads it as sRGB (its colour pictures, the skin and hair look-up
                                            tables); X-Snorm: 1 when the GPU reads it as -1..1 (signed BC4 / BC5: the bytes are 128 + 127 x value,
                                            oot/bntx.py SIGNED). Kept in cache/gameshaders/tex1024s.
"""
import io
import os
import re
import threading

TEX_DIM = 1024
TEX_CACHE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cache", "gameshaders", "tex%ds" % TEX_DIM)   # ("s": swizzled; tex1024 held them unswizzled)

_lock = threading.Lock()
_ctx = {}


def _context():
    with _lock:
        if not _ctx:
            from .files import Game
            from . import level
            _ctx["game"] = Game()
            _ctx["cat"] = level.catalog(_ctx["game"])
        return _ctx["game"], _ctx["cat"]


def status(q, body):
    from . import gameshaders
    return 200, gameshaders.status()


def shaders(q, body):
    from . import gameshaders
    t = q.get("type") or ""
    if not re.fullmatch(r"[A-Za-z0-9_]{1,96}", t): return 400, {"error": "bad-type", "message": "type: an actor type name"}
    game, cat = _context()
    try: return 200, gameshaders.for_type(game, cat, t)
    except Exception as e: return 200, {"ok": False, "why": "Could not read the game's shaders: %s" % e}


def tex(q, body):
    from . import bntx
    name = q.get("name") or ""
    if not re.fullmatch(r"[\w.\-]{1,160}", name): return 400, {"error": "bad-name", "message": "name: a texture name"}
    png, flag, sflag = os.path.join(TEX_CACHE, name + ".png"), os.path.join(TEX_CACHE, name + ".srgb"), os.path.join(TEX_CACHE, name + ".snorm")
    if not os.path.exists(png):
        game, _ = _context()
        try: d = game.read("Tex/%s.bntx.zs" % name)[0]
        except (FileNotFoundError, KeyError, ValueError): return 404, {"error": "no-texture", "message": name}
        from PIL import Image
        w, h, px = bntx.decode(d, TEX_DIM)
        fmt = bntx.info(d)["format"]
        px = bntx.swizzled(px, bntx.info(d)["channels"], bntx.signed(fmt))      # (unswizzled, a normal map gave the program its X twice and no Y, 2026-11-18)
        buf = io.BytesIO()
        Image.frombytes("RGBA", (w, h), px).save(buf, "PNG", compress_level=1)
        os.makedirs(TEX_CACHE, exist_ok=True)
        if fmt & 0xff == 6: open(flag, "wb").close()
        if bntx.signed(fmt): open(sflag, "wb").close()
        tmp = png + ".%d.tmp" % threading.get_ident()
        with open(tmp, "wb") as f: f.write(buf.getvalue())
        os.replace(tmp, png)
    with open(png, "rb") as f: data = f.read()
    return 200, RawPng(data, os.path.exists(flag), os.path.exists(sflag))


class RawPng(bytes):
    """a PNG answer: server.py's call() sends bytes as they are, with their ctype and headers"""
    ctype = "image/png"

    def __new__(cls, data, srgb, snorm=False):
        o = bytes.__new__(cls, data)
        o.headers = [("X-Srgb", "1" if srgb else "0"), ("X-Snorm", "1" if snorm else "0")]
        return o


ROUTES = {("GET", "/api/gameshaders/status"): status, ("GET", "/api/gameshaders"): shaders, ("GET", "/api/gameshaders/tex"): tex}
