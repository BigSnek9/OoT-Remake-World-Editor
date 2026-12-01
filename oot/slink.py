"""SLink2 (XLink2 "XLNK" v0x22) sound-hook table, BARS sound banks with BWAV clips, and the young Dark Link's own voice.

How each fact is known: [program] the game's code (main, read with the atlas tools, tasks/atlas/program.md), [files] the game's
files, [seen] measured on decoded game audio, [guess] not proven.

The XLNK file (SLink2/slink2.Product.111.bslnk.zs, 5.6 MB, one shared file) [files, program fn 0x102f300 = the user set-up]:
  header 0x60: magic, data size, version 0x22, numResParam, numResAssetParam, numTriggerOverwriteParam, u64 triggerOverwrite
  table pos, u64 local property name table pos, counts of local property names / enum names / direct values / randoms / curves /
  curve points, u64 ex region pos, numUser (u32 at 0x48: 1,216 users, NOT 1,581, which is the curve point count), u64
  condition table pos, u64 name table pos. Then u32 CRC32(user name) x numUser, sorted; padded to 8 [program 0x102f36c: add 7,
  and ~7]; u64 user offsets (absolute, in hash order). Then the param define table (its own size; 18 user params, 41 asset
  params, 10 trigger params), the asset param table right after it (each: u64 bit mask + one u32 ResParam per set bit), the
  trigger overwrite params, local property names, enum names, direct values (u32), randoms (8 B), curves (24 B), curve
  points (8 B), the ex region (arrange group params), the users, the condition table, the name table (to the end).
  ResParam u32 = (ref type << 24) | value: 0 direct value index, 1 name table offset, 2 curve, 3 random, 4 arrange param
  (ex region offset), 5 bit field.
  A user [program 0x102f400..0x102f4a0]: 0x38-byte header (u32 isSetup, u16 local properties, u16, u32 call tables, u32 assets,
  u32 random containers, action slots, actions, action triggers, properties, property triggers, always triggers, pad, u64
  trigger table pos from the user), u64 local property names, u32 user params, u16 sorted key indices (padded to 4),
  call tables (48 B: u64 key name, u16 asset/container index, u16 flag (bit 0 = container), s32, s32 parent, u32 guid,
  u32 CRC32(key), pad, u64 param pos (asset: in the asset param table; container: from the end of the call tables),
  u64 condition pos), containers (u32 type 0 switch / 1 random / 2 random no repeat / 3 blend ..., child start, end),
  then at the trigger table pos: action slots (16 B), actions (16 B), action triggers (40 B), properties (24 B),
  property triggers (32 B), always triggers. Every position in a user is relative (to the user, a table or the name table),
  so a user's bytes move as one block.
The BARS file (Sound/Resource/<user>.bars.zs) [files]: "BARS", size, BOM, version 0x0102, count, CRC32(asset name) x count
  (sorted), (AMTA offset, BWAV offset) x count, u32 0, the AMTAs (meta: name, peak, loudness), the BWAVs (64-aligned).
  A BWAV: header 0x10 (crc32 of the sample data, u16 prefetch, u16 channels), 0x4c per channel (codec 1 = DSP-ADPCM,
  rate, samples, prefetch samples, 16 coefficients, data offset ...). Prefetch clips hold only their first 14,336 samples;
  the rest streams from Sound/Resource/Stream/<asset>.bwav. In-bank clips may be long (542,381 samples in Player_Adult).
Which banks a user loads [files]: Sound/ResourceListPack/BarslistPack.Product.111.byml.zs BarslistTable[user] = {Bars: [...],
  ChoiceAsset: [...]}; Dark Link: Enemy.bars + Enemy_MiddleBoss_DarkLink.bars.

Dark Link's voice [seen, files]: 15 Vo_* keys (random-no-repeat containers of 2-3 assets, fired by AS[Lower] action triggers:
  CutS1/2/3, Rolling, SideStep, BackFlip ...) and Vo_Death (Act InterruptDie) play SE_Enemy_DarkLink_Voice_* (group ActorVoice).
  35 of his 40 clips are the adult hero's own recordings (Vo_PlAdult_*), same length to the sample (Death trimmed),
  pitched down by exactly 3 semitones (BackFlip, SideStep, RollAttack and Death: 5) with the formants moving with the pitch
  (no formant keeping), no time change, an EQ (about -3 dB at 0.8-1.6 kHz, +3 dB 1.6-3.2 kHz, +5 dB 3.2-6.4 kHz) and a gain
  set per clip. `young_voice` puts young Link's matching recordings through that same chain into a bank of the young one's own.
"""
import os, struct, zlib, threading

import numpy as np

SLINK = "SLink2/slink2.Product.111.bslnk.zs"
BARSLIST = "Sound/ResourceListPack/BarslistPack.Product.111.byml.zs"
BANK = "Sound/Resource/%s.bars.zs"
DARK = "Enemy_MiddleBoss_DarkLink"


# ================================================================================================================ XLNK
def _u32(b, o): return struct.unpack_from("<I", b, o)[0]
def _u64(b, o): return struct.unpack_from("<Q", b, o)[0]
def _cstr(b, o): return b[o: b.index(b"\0", o)].decode("utf-8")


HEAD = struct.Struct("<4sIIiii QQ iiiiii Q i4x QQ")       # 0x60 bytes [files, program]
CALL = struct.Struct("<QHHiiIIIQQ")                         # 48 bytes
TRIG_SIZES = (16, 16, 40, 24, 32)                            # action slot, action, action trigger, property, property trigger [program]


class XLink:
    """One XLNK file as its sections; `bytes()` puts it back byte for byte (proven on the game's file, tests/test_slink.py)."""

    def __init__(self, data):
        b = bytes(data)
        h = HEAD.unpack_from(b, 0)
        if h[0] != b"XLNK": raise ValueError("not an XLNK file")
        (self.magic, self.size, self.version, self.n_param, self.n_asset_param, self.n_overwrite, self.overwrite_pos,
         self.local_pos, self.n_local, self.n_enum, self.n_direct, self.n_random, self.n_curve, self.n_curve_point,
         self.ex_pos, n_user, self.cond_pos, self.name_pos) = h
        self.data = b
        self.hashes = list(struct.unpack_from("<%dI" % n_user, b, 0x60))
        at = (0x60 + 4 * n_user + 7) & ~7
        self.offsets = list(struct.unpack_from("<%dQ" % n_user, b, at))
        self.pd_pos = at + 8 * n_user
        self.pd = b[self.pd_pos: self.pd_pos + _u32(b, self.pd_pos)]
        self.ap_pos = self.pd_pos + len(self.pd)
        n_up, n_ap, _x, n_tp = struct.unpack_from("<IIII", b, self.pd_pos + 4)
        self.n_user_params, self.n_asset_params, self.n_trigger_params = n_up, n_ap, n_tp
        self.ap = b[self.ap_pos: self.overwrite_pos]
        self.overwrite = b[self.overwrite_pos: self.local_pos]
        self.locals = b[self.local_pos: self.ex_pos]
        order = sorted(range(n_user), key=lambda i: self.offsets[i])
        first = self.offsets[order[0]] if order else self.cond_pos
        self.ex = b[self.ex_pos: first]
        ends = [self.offsets[j] for j in order[1:]] + [self.cond_pos]
        self.blocks = {self.hashes[i]: b[self.offsets[i]: e] for i, e in zip(order, ends)}
        self.order = [self.hashes[i] for i in order]          # (users' blocks in file order)
        self.align = {self.hashes[i]: self.offsets[i] % 8 for i in order}
        self.conds = b[self.cond_pos: self.name_pos]
        self.names = b[self.name_pos:]
        self._pnames = None

    # ------------------------------------------------------------------------------------------------ writing
    def bytes(self):
        """the file, sections in the game's order; a section placed by the header keeps its start's place in 8 (its alignment)"""
        out = bytearray(0x60)
        n = len(self.hashes)
        out += struct.pack("<%dI" % n, *self.hashes)
        out += b"\0" * (-len(out) % 8)
        off_at = len(out)
        out += b"\0" * (8 * n)
        out += self.pd + self.ap

        def place(sec, was):
            if was is not None: out.extend(b"\0" * ((was - len(out)) % 8))
            p = len(out); out.extend(sec); return p
        ow = place(self.overwrite, self.overwrite_pos)
        lp = place(self.locals, self.local_pos)
        ex = place(self.ex, self.ex_pos)
        pos = {h: place(self.blocks[h], self.align[h]) for h in self.order}
        cp = place(self.conds, self.cond_pos)
        np_ = place(self.names, self.name_pos)
        struct.pack_into("<%dQ" % n, out, off_at, *[pos[h] for h in self.hashes])
        HEAD.pack_into(out, 0, b"XLNK", len(out), self.version, self.n_param, self.n_asset_param, self.n_overwrite, ow, lp,
                       self.n_local, self.n_enum, self.n_direct, self.n_random, self.n_curve, self.n_curve_point, ex, n, cp, np_)
        return bytes(out)

    # ------------------------------------------------------------------------------------------------ names and params
    def name(self, pos): return _cstr(self.names, pos)

    def find_name(self, s):
        """offset of s in the name table, or None"""
        k = b"\0" + s.encode("utf-8") + b"\0"
        if self.names.startswith(k[1:]): return 0
        i = self.names.find(k)
        return None if i < 0 else i + 1

    def add_name(self, s):
        p = self.find_name(s)
        if p is not None: return p
        p = len(self.names)
        if p + len(s) >= 1 << 24: raise ValueError("name table past 16 MB: a ResParam holds 24 bits")
        self.names += s.encode("utf-8") + b"\0"
        return p

    def param_names(self):
        """(user params, asset params, trigger params): [(name, type)] (type 0 int, 1 float, 2 bool, 3 enum, 4 string, 5 arrange)"""
        if self._pnames is None:
            cnt = self.n_user_params + self.n_asset_params + self.n_trigger_params
            base = 0x18; sp = base + 24 * cnt; out = []
            for i in range(cnt):
                npos, ty = struct.unpack_from("<QI", self.pd, base + 24 * i)
                out.append((_cstr(self.pd, sp + npos), ty))
            a, b = self.n_user_params, self.n_user_params + self.n_asset_params
            self._pnames = (out[:a], out[a:b], out[b:])
        return self._pnames

    def direct(self, i):
        return _u32(self.locals, 8 * self.n_local + 8 * self.n_enum + 4 * i)

    def value(self, raw, ty):
        rt, v = raw >> 24, raw & 0xFFFFFF
        if rt == 1: return self.name(v)
        if rt == 0:
            w = self.direct(v)
            return struct.unpack("<f", struct.pack("<I", w))[0] if ty == 1 else w
        return ("curve", "random", "arrange", "bits")[rt - 2] + ":%d" % v if 2 <= rt <= 5 else "ref%d:%d" % (rt, v)

    def asset_param_raw(self, pos):
        """(mask, [raw u32 ...]) of the asset param at pos (from the table's start)"""
        mask = _u64(self.ap, pos)
        n = bin(mask).count("1")
        return mask, list(struct.unpack_from("<%dI" % n, self.ap, pos + 8))

    def asset_params(self, pos):
        names = self.param_names()[1]
        mask, raws = self.asset_param_raw(pos)
        out, k = {}, 0
        for i in range(64):
            if mask >> i & 1:
                nm, ty = names[i]; out[nm] = self.value(raws[k], ty); k += 1
        return out

    def add_asset_param(self, mask, raws):
        """an asset param's position (from the table's start): where those bytes already are (the game reads a param by its
        position only, and its own users share params this way), else appended"""
        e = struct.pack("<Q%dI" % len(raws), mask, *raws)
        i = self.ap.find(e)
        while i >= 0:
            if i % 4 == 0: return i
            i = self.ap.find(e, i + 1)
        p = len(self.ap)
        self.ap += e
        self.n_asset_param += 1
        self.n_param += len(raws)
        return p

    # ------------------------------------------------------------------------------------------------ users
    def has(self, name): return zlib.crc32(name.encode()) in self.blocks

    def block(self, name):
        return self.blocks[zlib.crc32(name.encode()) if isinstance(name, str) else name]

    def set_user(self, name, blk):
        """add the user (or replace its bytes); its block goes where its hash sorts, as the game's users are kept"""
        h = zlib.crc32(name.encode())
        if h not in self.blocks:
            import bisect
            i = bisect.bisect(self.hashes, h)
            self.hashes.insert(i, h)
            after = self.hashes[i + 1] if i + 1 < len(self.hashes) else None
            self.order.insert(self.order.index(after) if after is not None else len(self.order), h)
        self.blocks[h] = bytes(blk)
        self.align.setdefault(h, None)   # (right after the user before it, no padding: the game's users sit at 4 or 0 in 8 [files])

    def user(self, name):
        """the user decoded: dict with locals, params, calls (each with its asset params or container), triggers"""
        b = self.block(name)
        hd = struct.unpack_from("<IHHIIIIIIIIII", b, 0)
        n_local, n_call, n_asset = hd[1], hd[3], hd[4]
        n_slot, n_act, n_atrig, n_prop, n_ptrig, n_always = hd[6:12]
        trig = _u64(b, 0x30)
        o = 0x38
        locals_ = [self.name(_u64(b, o + 8 * i)) for i in range(n_local)]; o += 8 * n_local
        up = self.param_names()[0]
        params = {up[i][0]: self.value(_u32(b, o + 4 * i), up[i][1]) for i in range(self.n_user_params)}
        o += 4 * self.n_user_params
        o += 2 * n_call + (2 * n_call) % 4
        ct, cont = o, o + CALL.size * n_call
        calls = []
        for i in range(n_call):
            kp, idx, flag, x, parent, guid, kh, _p, pp, cp = CALL.unpack_from(b, ct + CALL.size * i)
            c = {"i": i, "key": self.name(kp), "index": idx, "flag": flag, "parent": parent, "guid": guid, "cond": cp}
            if flag & 1:
                ty, s, e = struct.unpack_from("<Iii", b, cont + pp)
                c["container"] = {"type": ty, "children": (s, e)}
                if ty == 0:
                    c["container"]["watch"] = self.name(_u64(b, cont + pp + 16))
            else:
                c["asset"] = self.asset_params(pp)
            if cp != 0xFFFFFFFF: c["condition"] = self.condition(cp)
            calls.append(c)
        t = trig
        slots = []
        for i in range(n_slot):
            np_, s, e = struct.unpack_from("<Qhh", b, t + 16 * i); slots.append((self.name(np_), s, e))
        t += 16 * n_slot
        acts = []
        for i in range(n_act):
            np_, s, e = struct.unpack_from("<QII", b, t + 16 * i); acts.append((self.name(np_), s, e))
        t += 16 * n_act
        atr = []
        for i in range(n_atrig):
            guid, _u, ctb, start, end, flag, oh, ow = struct.unpack_from("<IIQQiHHQ", b, t + 40 * i)
            atr.append({"guid": guid, "call": ctb // CALL.size, "start": start, "end": end, "flag": flag, "overwrite": ow})
        t += 40 * n_atrig
        props = []
        for i in range(n_prop):
            np_, glob, s, e = struct.unpack_from("<QIII", b, t + 24 * i); props.append((self.name(np_), glob, s, e))
        t += 24 * n_prop
        ptr = []
        for i in range(n_ptrig):
            guid, flag, oh, ctb, cond, ow = struct.unpack_from("<IHHQQQ", b, t + 32 * i)
            ptr.append({"guid": guid, "call": ctb // CALL.size, "flag": flag, "cond": self.condition(cond),
                        "overwrite": ow})
        return {"locals": locals_, "params": params, "calls": calls, "slots": slots, "actions": acts, "action_triggers": atr,
                "properties": props, "property_triggers": ptr, "always": n_always, "counts": hd}

    def condition(self, pos):
        """a condition's words: (0 = switch, property type | compare << 8, enum index, value) or (1/2 = random, weight bits)..."""
        t = _u32(self.conds, pos)
        return struct.unpack_from("<4I" if t == 0 else "<2I", self.conds, pos)

    def call_table_pos(self, name):
        """(block, start of the call tables in it, count)"""
        b = self.block(name)
        n_local, n_call = struct.unpack_from("<HxxI", b, 4)
        o = 0x38 + 8 * n_local + 4 * self.n_user_params
        o += 2 * n_call + (2 * n_call) % 4
        return b, o, n_call

    def copy_user(self, src, new, rename):
        """add user `new` = user `src` with each asset whose RuntimeAssetName is a key of `rename` playing rename[key] instead:
        those assets get asset params of their own (a copy with that one string changed); nothing else differs"""
        b, ct, n_call = self.call_table_pos(src)
        blk = bytearray(b)
        names = [n for n, _ in self.param_names()[1]]
        bit = names.index("RuntimeAssetName")
        made = {}
        for i in range(n_call):
            at = ct + CALL.size * i
            kp, idx, flag, x, parent, guid, kh, _p, pp, cp = CALL.unpack_from(blk, at)
            if flag & 1: continue
            mask, raws = self.asset_param_raw(pp)
            if not mask >> bit & 1: continue
            k = bin(mask & ((1 << bit) - 1)).count("1")
            if raws[k] >> 24 != 1: continue
            old = self.name(raws[k] & 0xFFFFFF)
            if old not in rename: continue
            if pp not in made:
                raws[k] = (1 << 24) | self.add_name(rename[old])
                made[pp] = self.add_asset_param(mask, raws)
            struct.pack_into("<Q", blk, at + 32, made[pp])
        self.set_user(new, blk)
        return len(made)


# ================================================================================================================ BARS
class Bars:
    """A BARS bank: assets {name: (amta bytes, bwav bytes)}; `bytes()` puts the game's banks back byte for byte."""

    def __init__(self, data=None):
        self.assets, self.extra, self.version, self.tail = {}, b"\0\0\0\0", 0x0102, b""
        if data is None: return
        b = bytes(data)
        if b[:4] != b"BARS": raise ValueError("not a BARS file")
        self.version = struct.unpack_from("<H", b, 10)[0]
        self.tail = b[_u32(b, 4):]        # (7 of the game's 1,152 banks have one byte past their stated size [files])
        b = b[:_u32(b, 4)]
        n = _u32(b, 12)
        pr = struct.unpack_from("<%dI" % (2 * n), b, 16 + 4 * n)
        first = min(pr[0::2]) if n else len(b)
        self.extra = b[16 + 12 * n: first]
        ends = sorted(set(pr[0::2]) | set(pr[1::2]) | {len(b)})
        nxt = lambda o: ends[ends.index(o) + 1]
        for i in range(n):
            a, w = pr[2 * i], pr[2 * i + 1]
            amta = b[a: a + _u32(b, a + 8)]
            name = _cstr(amta, 0x24 + _u32(amta, 0x24))
            self.assets[name] = (amta, b[w: nxt(w)])

    def bytes(self):
        names = sorted(self.assets, key=lambda s: zlib.crc32(s.encode()))
        n = len(names)
        head = 16 + 12 * n + len(self.extra)
        am, o = [], head
        for s in names: am.append(o); o += len(self.assets[s][0])
        o = (o + 63) & ~63
        bw, at, last = [], {}, None
        for s in names:            # (one copy of a clip two assets share, as the game's banks keep them)
            w = self.assets[s][1]
            if w not in at:
                if last is not None: o = (o + 63) & ~63
                at[w] = o; o += len(w); last = w
            bw.append(at[w])
        out = bytearray(o)
        out[0:16] = struct.pack("<4sIHHI", b"BARS", o, 0xFEFF, self.version, n)
        struct.pack_into("<%dI" % n, out, 16, *[zlib.crc32(s.encode()) for s in names])
        struct.pack_into("<%dI" % (2 * n), out, 16 + 4 * n, *[v for p in zip(am, bw) for v in p])
        out[16 + 12 * n: head] = self.extra
        for s, a, w in zip(names, am, bw):
            amta, wav = self.assets[s]
            out[a: a + len(amta)] = amta; out[w: w + len(wav)] = wav
        return bytes(out) + self.tail


def bwav_info(w):
    """the first channel of a BWAV: dict of its fields"""
    pre, nch = struct.unpack_from("<HH", w, 0xC)
    codec, pan, rate, ns, nsp = struct.unpack_from("<HHIII", w, 0x10)
    coefs = struct.unpack_from("<16h", w, 0x20)
    off, = struct.unpack_from("<I", w, 0x40)
    ps, h1, h2 = struct.unpack_from("<Hhh", w, 0x54)
    return {"prefetch": pre, "channels": nch, "codec": codec, "rate": rate, "samples": ns, "prefetch_samples": nsp,
            "coefs": coefs, "offset": off, "ps": ps, "h1": h1, "h2": h2}


# ================================================================================================================ DSP-ADPCM
def dsp_decode(data, coefs, n, h1=0, h2=0):
    """Nintendo DSP-ADPCM: 8-byte frames of a header (predictor << 4 | scale) and 14 nibbles [files: decodes every clip]"""
    out = np.zeros(n, np.int32)
    nf = (n + 13) // 14
    fr = np.frombuffer(bytes(data[: 8 * nf]).ljust(8 * nf, b"\0"), np.uint8).reshape(nf, 8)
    nib = np.empty((nf, 14), np.int32)
    nib[:, 0::2] = fr[:, 1:] >> 4; nib[:, 1::2] = fr[:, 1:] & 15
    nib[nib >= 8] -= 16
    sc = (1 << (fr[:, 0] & 15).astype(np.int64)); pred = fr[:, 0] >> 4
    c = np.array(coefs, np.int64).reshape(8, 2)
    nibs = (nib.astype(np.int64) * sc[:, None]) << 11
    c1s, c2s = c[pred, 0].tolist(), c[pred, 1].tolist()
    nl = nibs.tolist(); res = []
    for f in range(nf):
        c1, c2, row = c1s[f], c2s[f], nl[f]
        for v in row:
            s = (v + 1024 + c1 * h1 + c2 * h2) >> 11
            s = -32768 if s < -32768 else 32767 if s > 32767 else s
            res.append(s); h2 = h1; h1 = s
    return np.array(res[:n], np.int32)


def _coefs(x):
    """8 predictor pairs (11-bit fixed point) for x: per-frame least-squares 2-tap predictors grouped by energy-weighted k-means"""
    x = x.astype(np.float64)
    n = len(x) // 14
    if n < 1: return [0] * 16
    idx = np.arange(14)[None, :] + 14 * np.arange(n)[:, None] + 2
    xp = np.concatenate([[0.0, 0.0], x, np.zeros(16)])
    y, a1, a2 = xp[idx], xp[idx - 1], xp[idx - 2]
    r11, r22, r12 = (a1 * a1).sum(1), (a2 * a2).sum(1), (a1 * a2).sum(1)
    r1y, r2y = (a1 * y).sum(1), (a2 * y).sum(1)
    det = r11 * r22 - r12 * r12
    ok = det > 1e-6 * (r11 * r22 + 1)
    c1 = np.where(ok, (r1y * r22 - r2y * r12) / np.where(ok, det, 1), np.where(r11 > 0, r1y / np.maximum(r11, 1e-9), 0))
    c2 = np.where(ok, (r2y * r11 - r1y * r12) / np.where(ok, det, 1), 0)
    P = np.stack([np.clip(c1, -7.9, 7.9), np.clip(c2, -7.9, 7.9)], 1)
    w = (y * y).sum(1) + 1.0
    cent = np.array([[0, 0], [1, 0], [2, -1], [1.8, -0.85], [1.5, -0.6], [0.9, 0.0], [1.95, -0.97], [1.2, -0.3]], float)
    for _ in range(12):
        d = ((P[:, None, :] - cent[None]) ** 2).sum(2); lab = d.argmin(1)
        for k in range(1, 8):           # (pair 0 stays 0, 0: silence and first frames)
            m = lab == k
            if m.any(): cent[k] = (P[m] * w[m, None]).sum(0) / w[m].sum()
    q = np.clip(np.round(cent * 2048), -32768, 32767).astype(int)
    return [int(v) for v in q.ravel()]


def dsp_encode(pcm, coefs=None):
    """(data bytes, coefs) for int16 samples: per frame the predictor and scale that fit best (chosen on the clean signal), then
    every nibble chosen against the decoder's own running state, so decoding gives exactly what was encoded"""
    x = np.asarray(pcm, np.int64)
    if coefs is None: coefs = _coefs(x)
    n = len(x); nf = (n + 13) // 14
    xp = np.concatenate([[0, 0], x, np.zeros(14 * nf - n + 2, np.int64)])
    idx = np.arange(14)[None, :] + 14 * np.arange(nf)[:, None] + 2
    y, a1, a2 = xp[idx], xp[idx - 1], xp[idx - 2]
    c = np.array(coefs, np.int64).reshape(8, 2)
    err = np.stack([(y * 2048 - (c[k, 0] * a1 + c[k, 1] * a2)) for k in range(8)])      # (8, nf, 14), 11-bit scaled
    worst = np.abs(err).max(2)
    pred = worst.argmin(0)
    m = worst[pred, np.arange(nf)] / 2048.0
    scale = np.zeros(nf, np.int64)
    for s in range(12): scale += (m > 7 * (1 << s)).astype(np.int64)
    out = bytearray(8 * nf)
    h1 = h2 = 0
    xl = y.tolist(); pl = pred.tolist(); sl = scale.tolist(); cl = c.tolist()
    for f in range(nf):
        best = None
        for s in (sl[f], sl[f] + 1):         # (one scale up only when the first clipped a nibble: the decoder's state drifted)
            if s > 12: break
            c1, c2 = cl[pl[f]]; g1, g2 = h1, h2; sc = (1 << s) << 11; nibs = []; e2 = 0; cut = False
            for v in xl[f]:
                base = c1 * g1 + c2 * g2 + 1024
                q = (v * 2048 - base + (sc >> 1)) // sc
                if q < -8: q = -8; cut = True
                elif q > 7: q = 7; cut = True
                r = (q * sc + base) >> 11
                r = -32768 if r < -32768 else 32767 if r > 32767 else r
                e2 += (r - v) * (r - v); nibs.append(q); g2 = g1; g1 = r
            if best is None or e2 < best[0]: best = (e2, s, nibs, g1, g2)
            if not cut: break
        _, s, nibs, h1, h2 = best
        o = 8 * f
        out[o] = (pl[f] << 4) | s
        for k in range(7): out[o + 1 + k] = ((nibs[2 * k] & 15) << 4) | (nibs[2 * k + 1] & 15)
    return bytes(out), coefs


def make_bwav(pcm, rate=48000, like=None):
    """a one-channel in-bank (not prefetch) DSP-ADPCM BWAV; fields not known are copied from `like`, a game BWAV of that kind"""
    data, coefs = dsp_encode(pcm)
    n = len(pcm)
    head = bytearray(like[:0x80]) if like is not None else bytearray(0x80)
    struct.pack_into("<4sHHIHH", head, 0, b"BWAV", 0xFEFF, 1, zlib.crc32(data), 0, 1)
    struct.pack_into("<HHIII", head, 0x10, 1, struct.unpack_from("<H", head, 0x12)[0] if like is not None else 2, rate, n, n)
    struct.pack_into("<16h", head, 0x20, *coefs)
    struct.pack_into("<II", head, 0x40, 0x80, 0x80)
    if like is None: struct.pack_into("<Ii", head, 0x48, 1, -1)
    struct.pack_into("<Hhh", head, 0x54, data[0] if data else 0, 0, 0)
    return bytes(head) + data


def make_amta(like, name, peak, gain_db, in_bank=True):
    """an AMTA for a new clip: `like` (the source clip's) renamed, its CRC, peak set, and its two loudness values and level moved
    by gain_db [guess: those three are level measures: they move with the level in the game's dark/adult pairs]"""
    a = bytearray(like[: 0x24 + _u32(like, 0x24)])
    a += name.encode() + b"\0"
    a += b"\0" * (-len(a) % 4)
    struct.pack_into("<I", a, 8, len(a))
    struct.pack_into("<I", a, 0x28, zlib.crc32(name.encode()))
    fl = _u32(a, 0x2C)
    struct.pack_into("<I", a, 0x2C, (fl & ~1) if in_bank else (fl | 1))
    _, rms, l1, l2 = struct.unpack_from("<4f", a, 0x38)
    g = 10 ** (gain_db / 20)
    struct.pack_into("<4f", a, 0x38, peak, rms * g, l1 + gain_db, l2 + gain_db)
    return bytes(a)


# ================================================================================================================ the dark processing
SEMI3, SEMI5 = 2 ** (-3 / 12), 2 ** (-5 / 12)
# [seen] the dark/adult pairs' EQ, dB, relative to the clip's overall level (mean of 22 same-length pairs, spread 1.2-1.7 dB)
EQ_BANDS = ((141, 1.8), (283, 0.1), (566, 1.1), (1131, -3.1), (2263, 3.0), (4525, 5.0), (9051, 3.0))


def _stft(x, N=2048, H=256):
    w = np.hanning(N); x = np.pad(x, (N // 2, N // 2 + N))
    n = 1 + (len(x) - N) // H
    return np.fft.rfft(x[np.arange(N)[None, :] + H * np.arange(n)[:, None]] * w, axis=1)


def _istft(X, length, N=2048, H=256):
    w = np.hanning(N); fr = np.fft.irfft(X, n=N, axis=1) * w
    out = np.zeros(H * (len(X) - 1) + N); ws = np.zeros_like(out)
    for i in range(len(X)):
        out[i * H: i * H + N] += fr[i]; ws[i * H: i * H + N] += w * w
    return (out / np.maximum(ws, 1e-6))[N // 2: N // 2 + length]


def pitch_shift(x, ratio):
    """every frequency x ratio, the length kept: a phase-vocoder stretch to len*ratio, then a band-limited resample to len.
    On the game's adult clips it gives the dark clips' spectra as closely as an ideal frequency scaling does (tests)"""
    x = np.asarray(x, np.float64); L = len(x)
    X = _stft(x)
    t = np.arange(0, len(X) - 1, 1.0 / ratio)
    i = t.astype(int); a = (t - i)[:, None]
    mag = (1 - a) * np.abs(X[i]) + a * np.abs(X[i + 1])
    dphi = np.angle(X[i + 1]) - np.angle(X[i])
    ph = np.angle(X[0]) + np.concatenate([np.zeros((1, X.shape[1])), np.cumsum(dphi[:-1], axis=0)])
    m = max(1, int(round(L * ratio)))
    y = _istft(mag * np.exp(1j * ph), m)
    Fy = np.fft.rfft(y); G = np.zeros(L // 2 + 1, complex); k = min(len(Fy), len(G)); G[:k] = Fy[:k]
    return np.fft.irfft(G, n=L) * (L / m)


def dark_eq(x, rate=48000):
    X = np.fft.rfft(x); f = np.fft.rfftfreq(len(x), 1 / rate)
    lf = np.log(np.maximum(f, 1)); bl = np.log([b for b, _ in EQ_BANDS]); bd = [d for _, d in EQ_BANDS]
    return np.fft.irfft(X * 10 ** (np.interp(lf, bl, bd) / 20), n=len(x))


def level_db(x, rate=48000):
    """the clip's level: RMS of its 20 ms blocks within 30 dB of its loudest block, in dB"""
    x = np.asarray(x, np.float64); H = rate // 50
    n = max(1, len(x) // H)
    e = np.array([np.mean(x[i * H:(i + 1) * H] ** 2) for i in range(n)]) + 1e-9
    return 10 * np.log10(np.mean(e[e > e.max() / 1000]))


PEAK_MAX = 0.78        # (the loudest of the game's dark voice clips peaks at 0.781 [files])


def darken(src, semis, target_db):
    """the dark voice chain on a clip [seen]: pitch down (3 or 5 semitones, formants with it, length kept), the EQ, then the level of
    the game's dark clip it stands for (peak held at PEAK_MAX); int16 samples"""
    y = dark_eq(pitch_shift(src, 2 ** (-semis / 12)))
    y *= 10 ** ((target_db - level_db(y)) / 20)
    pk = np.abs(y).max() / 32768
    if pk > PEAK_MAX: y *= PEAK_MAX / pk
    return np.clip(np.round(y), -32768, 32767).astype(np.int16)


# ================================================================================================================ the young one's voice
# Dark Link's clip (SE_Enemy_DarkLink_Voice_<x>) -> (young Link's recording it is made from, semitones down, how the source is known)
# "pair": [seen] the dark clip is that adult clip (same name in the hero's banks, same length to the sample) pitched down;
# "name": [guess] the dark clip has no matching adult recording (a separate take), so the young line of that name is used.
VOICE = {
    "SwordAttack_S_01": ("SwordAttack_S_01", 3, "pair"), "SwordAttack_S_02": ("SwordAttack_S_02", 3, "pair"),
    "SwordAttack_S_03": ("SwordAttack_S_03", 3, "pair"),
    "SwordAttack_M_01": ("SwordAttack_M_01", 3, "pair"), "SwordAttack_M_02": ("SwordAttack_M_02", 3, "pair"),
    "SwordAttack_M_03": ("SwordAttack_M_03", 3, "pair"),
    "SwordAttack_B_01": ("SwordAttack_B_02", 3, "pair"), "SwordAttack_B_02": ("SwordAttack_B_03", 3, "pair"),
    "SwordAttack_B_03": ("SwordAttack_B_05", 3, "pair"),
    "SwordAttack_OnSword_01": ("SwordAttack_B_02", 3, "pair"), "SwordAttack_OnSword_02": ("SwordAttack_B_03", 3, "pair"),
    "SwordAttack_OnSword_03": ("SwordAttack_B_05", 3, "pair"),
    "SideStep_01": ("SideStep_03", 5, "pair"), "SideStep_02": ("SideStep_04", 5, "pair"),
    "BackFlip_01": ("BackFlip_01", 5, "pair"), "BackFlip_02": ("BackFlip_02", 5, "pair"),
    "RollAttack_01": ("RollAttack_01", 5, "pair"), "RollAttack_03": ("RollAttack_03", 5, "name"),
    "Damage_S_01": ("Damage_S_01", 3, "pair"), "Damage_S_02": ("Damage_S_02", 3, "pair"), "Damage_S_03": ("Damage_S_03", 3, "pair"),
    "Damage_M_01": ("Damage_M_01", 3, "pair"), "Damage_M_02": ("Damage_M_02", 3, "name"), "Damage_M_03": ("Damage_M_03", 3, "pair"),
    "Damage_B_01": ("Damage_B_01", 3, "name"), "Damage_B_02": ("Damage_B_02", 3, "name"), "Damage_B_03": ("Damage_B_03", 3, "pair"),
    "Shield_B_01": ("Shield_B_02", 3, "pair"), "Shield_B_02": ("Shield_B_01", 3, "pair"),
    "JumpAttack_01": ("JumpAttack_01", 3, "pair"), "JumpAttack_02": ("JumpAttack_03", 3, "pair"),
    "ChargeAttack_01": ("RotaryCut_B_01", 3, "pair"), "ChargeAttack_02": ("RotaryCut_B_02", 3, "pair"),
    "ChargeAttack_03": ("RotaryCut_B_03", 3, "pair"),
    "SwordCharge_01": ("RC_Store_01", 3, "pair"), "SwordCharge_02": ("RC_Store_02", 3, "pair"),
    "ReturnToWait_01": ("ZeroBullet_01", 3, "pair"),       # (adult ZeroBullet_01 = ZeroMasterSword_01, the same take)
    "ReturnToWait_02": ("ZeroBullet_02", 3, "name"),       # [guess] its adult take is Dm_MelodyGet_Spilit_02, which young Link has not
    "ReturnToWait_03": ("ZeroTool_01", 3, "name"),         # [guess] no adult take found
    "Death_01": ("WallMasterReturn_Scream01", 5, "pair"),  # (adult FallingScream_For_Demo_02 = WallMasterReturn_Scream01, trimmed)
}
DARK_CLIP = "SE_Enemy_DarkLink_Voice_"
YOUNG_CLIP = "Vo_PlChild_"


def clip_name(new_user, x): return "SE_%s_Voice_%s" % (new_user, x)


def _clip(game, bank, name):
    """(int samples, AMTA, BWAV) of a clip: in-bank, or prefetch + its stream file (Sound/Resource/Stream/<name>.bwav)"""
    amta, w = bank.assets[name]
    i = bwav_info(w)
    if i["prefetch"]:
        w = game.read("Sound/Resource/Stream/%s.bwav" % name)[0]; i = bwav_info(w)
    return dsp_decode(w[i["offset"]:], i["coefs"], i["samples"], i["h1"], i["h2"]), amta, w


_CACHE, _LOCK = {}, threading.Lock()
DISK = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cache", "voice")
MAKER = 1       # (raise when the chain or the encoder changes: the kept banks are made again)


def _stamp(game):
    """what the young bank is made from: the two banks and the stream folder (sizes and times), and MAKER"""
    parts = [str(MAKER)]
    for p in (BANK % DARK, BANK % "Player_Child", "Sound/Resource/Stream"):
        try: st = os.stat(game.path(p)); parts.append("%s:%d:%d" % (p, st.st_size, int(st.st_mtime)))
        except OSError: parts.append(p + ":-")
    return "%08x" % zlib.crc32("|".join(parts).encode())


def young_bank(game, new_user):
    """(BARS bytes of the young one's voice, {dark clip name: new clip name}). Made once (about 2 s), then kept per process and in
    cache/voice/<new_user>.<stamp>.bars (a build reads it back in milliseconds)"""
    key = (getattr(game, "folder", None), new_user)
    with _LOCK:
        if key in _CACHE: return _CACHE[key]
    rename = {DARK_CLIP + x: clip_name(new_user, x) for x in VOICE}
    path = os.path.join(DISK, "%s.%s.bars" % (new_user, _stamp(game)))
    try:
        with open(path, "rb") as f: res = (f.read(), rename)
        if set(Bars(res[0]).assets) == set(rename.values()):
            with _LOCK: _CACHE[key] = res
            return res
    except (OSError, ValueError):
        pass
    dark = Bars(game.read(BANK % DARK)[0])
    child = Bars(game.read(BANK % "Player_Child")[0])
    like = next(w for a, w in child.assets.values() if not bwav_info(w)["prefetch"] and bwav_info(w)["channels"] == 1)
    out, rename = Bars(), {}
    out.version, out.extra = dark.version, dark.extra
    for x, (src, semis, _how) in sorted(VOICE.items()):
        d, _a, _w = _clip(game, dark, DARK_CLIP + x)
        s, amta, _w2 = _clip(game, child, YOUNG_CLIP + src)
        y = darken(s, semis, level_db(d))
        name = clip_name(new_user, x)
        gain = level_db(y) - level_db(s)
        out.assets[name] = (make_amta(amta, name, float(np.abs(y.astype(np.int32)).max()) / 32768, gain), make_bwav(y, like=like))
        rename[DARK_CLIP + x] = name
    res = (out.bytes(), rename)
    with _LOCK: _CACHE[key] = res
    try:
        os.makedirs(DISK, exist_ok=True)
        for old in os.listdir(DISK):       # (an older stamp of this user's bank: not needed again)
            if old.startswith(new_user + ".") and old.endswith(".bars"): os.remove(os.path.join(DISK, old))
        with open(path + ".tmp", "wb") as f: f.write(res[0])
        os.replace(path + ".tmp", path)
    except OSError:
        pass
    return res


def add_user_bars(barslist, new_user, own_bank):
    """BarslistPack bytes with BarslistTable[new_user] = Dark Link's banks and choice assets + own_bank; other rows kept"""
    import copy
    from . import byml
    ver, root, be = byml.read(barslist)
    t = root["BarslistTable"]
    row = copy.deepcopy(t[DARK])
    bars = list(row["Bars"])
    if own_bank + ".bars" not in bars: bars.append(own_bank + ".bars")
    row["Bars"] = bars
    t[new_user] = row
    return byml.write(root, ver, be)


def young_voice(game, new_user, slink=None, barslist=None):
    """The young Dark Link's own voice, the game's way: [(path, bytes, dictionary id)] to write:
      - SLink2 table with user `new_user` added (Dark Link's user with only its voice assets playing the new clips; every other
        user kept: pass `slink`, the file's current bytes, when another part of the editor changed it first),
      - Sound/Resource/<new_user>.bars.zs, the young clips (young Link's recordings through the dark chain),
      - the BarslistPack with a row for `new_user` (pass `barslist` to merge into a changed one).
    Point the young one's SLinkParam UserName and its ActorInfo SLinkUserName at new_user. Size table: see size_like."""
    import re
    from .files import frame_dict_id
    if not re.fullmatch(r"[A-Za-z0-9_]{1,200}", new_user or "") or os.path.exists(game.path(BANK % new_user)):
        raise ValueError("young_voice: %r is not a new user name (letters, digits, _; not one of the game's)" % (new_user,))
    did = lambda p: frame_dict_id(open(game.path(p), "rb").read(64))
    if slink is None: slink = game.read(SLINK)[0]
    if barslist is None: barslist = game.read(BARSLIST)[0]
    bank, rename = young_bank(game, new_user)
    x = XLink(slink)
    x.copy_user(DARK, new_user, rename)
    return [(SLINK, x.bytes(), did(SLINK)), (BANK % new_user, bank, did(BANK % DARK)),
            (BARSLIST, add_user_bars(barslist, new_user, new_user), did(BARSLIST))]


def size_like(new_user):
    """{size-table key: the game file it is like}: the new bank gets Dark Link's bank's row (plus what it is bigger). The changed
    SLink2 table and BarslistPack are game files: the size table script raises their rows by what they grew."""
    return {(BANK % new_user)[:-3]: (BANK % DARK)[:-3]}
