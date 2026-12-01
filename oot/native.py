"""Which enemies fight in which area (a reported bug, 2026-11-12: wolfos, like-like, armos and beamos placed in Hyrule Field Child
stood still; only the octorok and tektite, which the game places there itself, fought).

Data only: an enemy is *native* to an area when the original layouts place that type there (`build.Index.areas`, built
while the whole game is read once). Everything else is "unproven": it may not fight there. Enemies seen fighting outside
their native areas in a quiet game run are listed in `FOUGHT` with the run, so they are not flagged there. To loosen
the rule later, add rows to `FOUGHT` (or, if a data fix is found, relax `status`). Nothing here writes files."""

# (area, enemy type) -> evidence. Seen fighting in game although the original layouts do not place the type there.
# Source: tasks/STATUS_D.md "Now" (2026-11-12) and the D1 results; runs\maker\18_* and 13.
FOUGHT = {
    ("DesertColossus", "Enemy_Octorok"): "game test run 18 (Desert Colossus Child): hurt Link",
    ("DesertColossus", "Enemy_Keese"): "game test run 18 (Desert Colossus Child): hurt Link",
    ("DesertColossus", "Enemy_LikeLike"): "game test run 18 (Desert Colossus Child): hurt Link",
    ("DesertColossus", "Enemy_ReDead"): "game test run 18 (Desert Colossus Child): hurt Link",
    ("DesertColossus", "Enemy_Wolfos"): "game test run 13 (Desert Colossus Child): attacked at once",
    ("GoronCity", "Enemy_Tektite_Red"): "game test D1 1 (Goron City Child): copied from Death Mountain Trail, hurt Link",
}


def is_enemy(typ):
    return isinstance(typ, str) and typ.startswith("Enemy_")


def status(areas, area, typ):
    """`areas`: {type: {area: placements}} (build.Index.areas). -> {"type", "area", "fights", "here", "inGame",
    "elsewhere", "evidence"?}. fights: "native" (the game places it in this area), "seen" (seen fighting here in a game
    run), "unproven" (neither: may not fight here)."""
    where = areas.get(typ, {})
    here = where.get(area, 0)
    out = {"type": typ, "area": area, "here": here, "inGame": sum(where.values()),
           "elsewhere": [a for a, _ in sorted(where.items(), key=lambda kv: (-kv[1], kv[0])) if a != area][:5]}
    if here: out["fights"] = "native"
    elif (area, typ) in FOUGHT: out["fights"], out["evidence"] = "seen", FOUGHT[(area, typ)]
    else: out["fights"] = "unproven"
    return out


def routes(ApiError, game, kit_load, area_names):
    """GET /api/native?area=<Area>[&types=a,b]: `status` for each type (default: the kit's enemy pieces, with their
    piece id). `area` may also be a set id ("HyruleField/HyruleField_Child")."""
    from . import build

    def native(q, body):
        area = (q.get("area") or "").split("/")[0]
        if area not in area_names(): raise ApiError(404, "no-area", f"{q.get('area')!r} is not an area of the game")
        idx = build.Builder(game).index
        if q.get("types"):
            pieces = [(t, None) for t in q["types"].split(",") if t]
        else:
            pieces = [(p["type"], p["id"]) for p in kit_load()["pieces"] if p.get("category") == "Enemies"]
        rows = []
        for t, pid in pieces:
            r = status(idx.areas, area, t)
            if pid: r["piece"] = pid
            rows.append(r)
        return 200, {"area": area, "enemies": rows}

    return {("GET", "/api/native"): native}
