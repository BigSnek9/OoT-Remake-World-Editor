"""Size-table rows for NEW model files (MAKER 36; files only).

The game gives each file the size its resource size table lists (mods\\zz_SizeTable\\size_table.py writes the one shared table); a file the table does not list is "sized by the game
itself" (proven in the game for the small logic modules). A recoloured enemy ships a NEW model file (`Model/<variant>.<variant>.bfres.zs`, 1 to 11 MB): the Red Bubble's copy (963,480 bytes)
loaded and showed its colour, the Stalfos' (1.6 MB), Tektite's (4.2 MB) and Wolfos' (10.9 MB) never appeared; the game lists every original model at its size plus 1 to 6 per cent, and
the unlisted copy that loaded is the one under 1 MB (1,048,576): the guess is that an unlisted file gets a default 1 MB. `add_unlisted` gives every new file under `Model/` in an enabled
mod a row of its own size (rounded up to 32 bytes) plus 0x400, the margin size_table.py gives a listed new file; it edits the table size_table.py just wrote. Not seen in the game.

HINTS (2026-11-16, the cut copies: oot/cut.py). A mod may say which game file a new file is a copy of: `romfs/ZeldaMaker/size_hints.json`, {new key: the game file's key}. Such a file gets the
game file's own entry, raised by what it grew (0 for a same-size copy), whatever its folder: the game's own numbers (a model's entry is its size plus 21 to 40 KB, a collision mesh's plus
about 380 bytes), not a guessed margin."""
import importlib.util
import json
import os

HINTS = "ZeldaMaker/size_hints.json"

PREFIXES = ("Model/",)


def _load(mods):
    p = os.path.join(mods, "zz_SizeTable", "size_table.py")
    spec = importlib.util.spec_from_file_location("zz_size_table", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def add_unlisted(mods, romfs=None, prefixes=PREFIXES):
    """add a row for each file under `prefixes` of an enabled mod (mods\\<mod>\\romfs) that the shared table does not list -> [(key, size, row)]; [] when there is no table yet"""
    st = _load(mods)
    if romfs: st.ROMFS = romfs
    st.DICTS = None
    out_dir = os.path.join(mods, "zz_SizeTable", "romfs", st.TABLE_DIR)
    if not os.path.isdir(out_dir): return []
    tables = [f for f in os.listdir(out_dir) if f.endswith(".rsizetable.zs")]
    if len(tables) != 1: return []
    path = os.path.join(out_dir, tables[0])
    table = st.Table(st.zstd.decompress(open(path, "rb").read()))
    added = []
    for mod in sorted(os.listdir(mods), key=str.lower):
        root = os.path.join(mods, mod, "romfs")
        if mod == "zz_SizeTable" or mod[:1] in "-_" or not os.path.isdir(root): continue
        try:
            with open(os.path.join(root, *HINTS.split("/")), encoding="utf-8") as hf: hints = json.load(hf)
            if not isinstance(hints, dict): hints = {}
        except (OSError, ValueError):
            hints = {}
        for dp, _, files in os.walk(root):
            for f in files:
                rel = os.path.relpath(os.path.join(dp, f), root).replace(os.sep, "/")
                key = rel[:-3] if rel.endswith(".zs") else rel
                like = hints.get(key)
                if not rel.startswith(prefixes) and not isinstance(like, str): continue
                if table.get(key) is not None: continue
                size = st.unpacked_size(os.path.join(dp, f))
                row = st.round32(size) + 0x400
                if isinstance(like, str) and table.get(like) is not None:      # (a copy of a game file: that file's entry, plus what it grew)
                    src = next((q for q in (os.path.join(st.ROMFS, *like.split("/")) + ".zs", os.path.join(st.ROMFS, *like.split("/"))) if os.path.isfile(q)), None)
                    if src: row = table.get(like) + max(0, st.round32(size) - st.round32(st.unpacked_size(src)))
                table.set(key, row)
                added.append((key, size, row))
    if added: open(path, "wb").write(st.zstd.compress(table.bytes(), level=3))
    return added
