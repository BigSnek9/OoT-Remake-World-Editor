"""The RSDB Tag table: which actors carry which tags (outside review 2026-11-12; read from the game's file, round-trips byte for byte). NOT run in game.

`RSDB/Tag.Product.111.rstbl.byml.zs` is not one row per actor. It is a BYML map of four values:
  PathList  13,047 strings in triples ('Work/Actor/', '<ActorName>', '.engine__actor__ActorParam.gyml'), one triple per actor (4,348), sorted by name, and a last triple for the
            scene `FormalScene` ('Work/Scene/', 'FormalScene', '.engine__scene__SceneParam.gyml'): 4,349 rows
  TagList   167 tag names ('Amos', 'AlwaysPerceivedNPC', 'ContactExplode', ...)
  BitTable  a bit matrix, one row per actor (the PathList order), 167 bits per row, **bit `row * 167 + tag`, least significant bit first**, padded to whole bytes
            (4,349 x 167 = 726,283 bits = 90,786 bytes). Checked on actors whose tags can be predicted: `AbilityChangeAreaForSceneChange` has the tag
            'AbilityChangeAreaForScenceChange'; `Enemy_Amos` has 'Amos'; `Enemy_Stalfos` 'ContactExplode' and 'DefeatEnemyForDailyReport'
  RankTable 167 x 136 u32, little endian: `rank[tag][k]` = how many of the first `min(rows, 32 * (k + 1))` actors have that tag (136 = ceil(4,349 / 32)): a rank directory for
            counting a tag's actors, **verified on all 22,712 entries**
Everything that asks "does this actor have tag X" (the target lock, battle music, which switches react (the 'Amos' tag), enemy-counting groups ...) finds an actor by its name in
PathList: a clone we build (an enemy variant `Enemy_X_Mk<hex>`, a generated floor switch `<skin>_MkA`, solid scenery `<base>_MkS`, a character clone) is not there, so it has no tags.
`add` gives each clone the base's bits: its triple goes in at its sorted place, every row after it moves down one, and both tables are rebuilt. A base that is not in the table
(plain scenery such as `Land_Kokiri_Rock_A_07`) has no tags, so its clone is left out as well: the same as the base.

Also checked (the same review): `RSDB/XLinkPropertyTable` and `XLinkPropertyTableList` are keyed by the XLink user's property table name (`Work/XLink/PropertyTableParam/Enemy_Stalfos`,
`.../PropertyTableListParam/Enemy_Stalfos`), which the actor's ActorParam names through its XLink component: every clone's ActorParam keeps the base's XLink / SLink / ELink refs
unchanged (oot/enemyset.py, oot/platevariant.py, oot/solid.py and npc_pack.clone_pack copy the Components and change only the ones they name), so they need no row. `EventSetting` only
lists `Enemy_Stalfos` inside the asset lists of cutscenes (`Dm_..._Enemy_Stalfos_Haribote`): it is keyed by the event, not the actor, so an enemy clone needs no row there (a talking
character's clone gets its EventSetting rows from npc_pack).
"""
import bisect
import struct

from . import byml

TABLE = "Tag"
PREFIX, SUFFIX = "Work/Actor/", ".engine__actor__ActorParam.gyml"
BLOCK = 32   # (rows per RankTable entry)


class TagError(ValueError):
    pass


class TagTable:
    def __init__(self, raw):
        v, root, be = byml.read(raw)
        self.version, self.big_endian, self.root = v, be, root
        pl = list(root["PathList"])
        if len(pl) % 3: raise TagError("PathList is not a list of path triples")
        self.names = pl[1::3]
        self.fix = [(pl[i], pl[i + 2]) for i in range(0, len(pl), 3)]   # (each triple's own prefix and suffix: the actors', and the scene's)
        self.tags = list(root["TagList"])
        n, t = len(self.names), len(self.tags)
        bits = bytes(root["BitTable"])
        if len(bits) != (n * t + 7) // 8: raise TagError("BitTable is not one bit per actor and tag")
        whole = int.from_bytes(bits, "little")
        mask = (1 << t) - 1
        self.rows = [(whole >> (i * t)) & mask for i in range(n)]
        # (the sorted run: the actor triples, which come first; anything else (the scene) follows)
        self.sorted_len = next((i for i, f in enumerate(self.fix) if f != (PREFIX, SUFFIX)), n)
        if any(self.names[i] > self.names[i + 1] for i in range(self.sorted_len - 1)): raise TagError("the actor names are not sorted")
        self.index = {nm: i for i, nm in enumerate(self.names) if self.fix[i] == (PREFIX, SUFFIX)}

    def tags_of(self, name):
        """the tag names of actor `name` (None when it is not in the table)"""
        i = self.index.get(name)
        return None if i is None else [self.tags[k] for k in range(len(self.tags)) if self.rows[i] >> k & 1]

    def add(self, new, base):
        """a row for `new` with `base`'s bits, at its sorted place; False when `base` has none or `new` is already there"""
        if new in self.index or base not in self.index: return False
        row = self.rows[self.index[base]]
        pos = bisect.bisect_left(self.names, new, 0, self.sorted_len)
        self.names.insert(pos, new)
        self.fix.insert(pos, (PREFIX, SUFFIX))
        self.rows.insert(pos, row)
        self.sorted_len += 1
        self.index = {nm: i for i, nm in enumerate(self.names) if self.fix[i] == (PREFIX, SUFFIX)}
        return True

    def bit_table(self):
        t = len(self.tags)
        whole = 0
        for i, r in enumerate(self.rows): whole |= r << (i * t)
        return whole.to_bytes((len(self.rows) * t + 7) // 8, "little")

    def rank_table(self):
        n, t = len(self.rows), len(self.tags)
        blocks = (n + BLOCK - 1) // BLOCK
        out = []
        for tag in range(t):
            run, k = 0, 0
            for i in range(n):
                run += self.rows[i] >> tag & 1
                if (i + 1) % BLOCK == 0 or i == n - 1:
                    out.append(run)
                    k += 1
            while k < blocks:   # (not reached: blocks is exact)
                out.append(run)
                k += 1
        return struct.pack("<%dI" % len(out), *out)

    def encode(self):
        """the table as the game stores it (decompressed BYML)"""
        pl = []
        for nm, (a, b) in zip(self.names, self.fix): pl += [a, nm, b]
        self.root["PathList"] = pl
        self.root["BitTable"] = byml.Binary(self.bit_table())
        self.root["RankTable"] = byml.Binary(self.rank_table())
        return byml.write(self.root, self.version, self.big_endian)


def read(game):
    """(TagTable, info) of the game's table; info = {path, dictId, size}"""
    from .npc_pack import table_path
    rel = table_path(game, TABLE)
    raw, did = game.read(rel)
    return TagTable(raw), {"path": rel, "dictId": did, "size": len(raw)}


def proof(game, data, added):
    """checks a written Tag table (`data` decompressed) against the game's: every `added` name is in it once, and taking them out again gives the game's exact
    bytes (so every other actor kept its place and its tags). Returns the proof text; raises TagError otherwise. (The character builder's check: the Tag table is
    not a list of rows, so `npc.rows_proof` cannot read it; it crashed every character build from the day characters got Tag rows.)"""
    from .npc_pack import table_path
    raw, _ = game.read(table_path(game, TABLE))
    t = TagTable(data)
    gone = set(added)
    missing = sorted(gone - set(t.index))
    if missing: raise TagError("Tag table: no row for %s" % ", ".join(missing))
    keep = [i for i, nm in enumerate(t.names) if not (nm in gone and t.fix[i] == (PREFIX, SUFFIX))]
    if len(keep) != len(t.names) - len(gone): raise TagError("Tag table: an added name is there more than once")
    t.names, t.fix, t.rows = [t.names[i] for i in keep], [t.fix[i] for i in keep], [t.rows[i] for i in keep]
    if t.encode() != raw: raise TagError("Tag table: the existing rows did not survive byte-exact")
    return "%d rows kept byte-exact, %d added" % (len(keep), len(gone))


def files(game, pairs, wanted=None):
    """the Tag table with a row for each `pairs` (new actor, base actor), merged into `wanted`'s copy when the build already wrote one:
    [{path, data (decompressed), dict_id, original_size, rows: the names added}] (empty when none of them has a base in the table)"""
    from .npc_pack import table_path
    rel = table_path(game, TABLE)
    have = (wanted or {}).get(rel)
    raw, did = game.read(rel)
    table = TagTable(have[0] if have is not None else raw)
    added = [new for new, base in pairs if table.add(new, base)]
    if not added: return []
    return [{"path": rel, "data": table.encode(), "dict_id": have[1] if have is not None else did,
             "original_size": have[2] if have is not None else len(raw), "rows": added}]
