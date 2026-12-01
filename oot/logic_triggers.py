"""Generated logic modules, registered with oot.trigger (imported by trigger.load_providers).

enemies -> chest_appear (several enemies: yes; UNTESTED in game: the module makes the chest appear when every listed enemy is dead,
but a real kill has not been seen yet, tasks/STATUS_D.md "Now"):
  the game's own one-switch chest group is copied by oot.appear.apply (with a hidden stand-in switch: the template's switch slot stays
  in the module, because a module without it crashed the game), then its AiGroups entry is pointed at a new module made by
  oot.ainb_gen.make_defeat_module (keep=True): one enemy slot per listed enemy, an AND over their Dead outputs, which feeds the
  nested appear module's EventRequestTrigger. The module file goes to Logic/<name>.logic.module.ainb (plain, like the game's).
"""
import copy
import hashlib

from . import appear, ainb_gen, byml, trigger
from .build import ChangeError, W, hexh, mod_key, parse_hash

HIDE_BELOW = 4.0      # the stand-in switch sits this far under the chest (metres)
UNTESTED = ("enemies-untested", "The chest appears when every one of these enemies is defeated. It is built from the game's own objects, "
            "but has not been tried in the game yet.")


def enemies_chest(b, lay, trig, cid, made, warn, touched):
    on, t = trig["when"]["on"], trig["then"]
    if not on: raise ChangeError("trigger: pick the enemies to defeat")
    how = t.get("how") or "drop"
    style = "materialize" if how == "magic" else "drop"
    ch = parse_hash(t["target"], made)
    _, chest = lay.find(ch)
    if chest is None: raise ChangeError(f"trigger: no chest {hexh(ch)} in {lay.id}")
    enemies = []
    for x in on:
        h = parse_hash(x, made)
        a = lay.find(h)[1]
        if a is None: raise ChangeError(f"trigger: no object {hexh(h)} in {lay.id} to defeat")
        if not str(a["Gyaml"]).startswith("Enemy_"): raise ChangeError(f"trigger: {a['Gyaml']} {hexh(h)} is not an enemy")
        if h in enemies: raise ChangeError(f"trigger: {hexh(h)} is listed twice")
        enemies.append(h)
    # the stand-in switch: a copy of the template's switch, hidden under the chest
    sw_type = "Obj_SwitchHit_A_05" if style == "drop" else "Obj_StepSwitch_A_01"
    tlay, ag0, roles = appear._template(b.game, sw_type, "chest", style, lay.id)
    sw = copy.deepcopy(tlay.find(roles["switch"])[1])
    sh = b.fresh_hash(lay, f"{cid}#standin", made)
    made[f"{cid}#standin"] = sh
    sw["Hash"] = byml.U64(sh)
    sw["SRTHash"] = byml.U32(int.from_bytes(hashlib.blake2b(sh.to_bytes(8, "little"), digest_size=4).digest(), "little"))
    sw["Phive"] = {"Placement": {"ID": byml.U64(sh)}}
    sw["Links"] = []
    tr = [float(v) for v in chest["Translate"]]
    sw["Translate"] = [tr[0], tr[1] - HIDE_BELOW, tr[2]]
    lay.root["Static"].setdefault("Actors", []).append(sw)
    touched[sh] = "add"
    cond = {"id": cid, "set": lay.id, "chest": hexh(ch), "on": [hexh(sh)], "style": style}
    line = appear.apply(b, lay, cond, cid, made, warn, touched)
    # the group the copy made: its Logic string and References
    gh = parse_hash(made[f"{cid}#group"])
    grp = next(g for g in lay.root["Static"]["AiGroups"] if int(g["Hash"]) == gh)
    template_file = grp["Logic"].rsplit("/", 1)[-1][:-len(".ain")] + ".ainb"          # X.logic.module.ainb
    name = "MkDefeat_" + hashlib.blake2b(f"{mod_key(b)}/{lay.id}/{cid}".encode(), digest_size=4).hexdigest()
    ids = [f"Enemy_mk{i:02d}_{hexh(h)[-6:]}" for i, h in enumerate(enemies)]
    import os
    data, rel = ainb_gen.make_defeat_module(os.path.join(b.game.folder, "romfs", "Logic"), name, ids, style, "enemy",
                                            keep=True, template=template_file)
    b.extra_files[rel] = (data, None, None)
    grp["Logic"] = "Logic/Module/%s/%s.logic.module.ain" % (name, name)
    tmpl = next(r for r in grp["References"] if int(r["Reference"]) == sh)
    for eid, h in zip(ids, enemies):
        nr = copy.deepcopy(tmpl)
        nr["Id"], nr["Path"] = eid, eid
        nr["Reference"] = byml.U64(h)
        grp["References"].insert(0, nr)
    warn.append(W("info", UNTESTED[0], UNTESTED[1], change=cid, set=lay.id, hash=ch))
    return f"{line}; instead of the switch, {len(enemies)} enemies defeated (module {name})"


trigger.register_logic("enemies", "chest_appear", enemies_chest, multi=True,
                       note="Every listed enemy must be defeated. Built from the game's own objects; not tried in the game yet.")
