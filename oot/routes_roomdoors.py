"""GET /api/roomdoors (mounted by server.py, as every oot/routes_*.py): the doors that have two sides and where the game's own doorway boxes stand round
each, for the editor's door sides (web/js/edit/roomdoors.js; oot/roomdoors.py, tasks/ROOMS_PLAN.md Step C).
  -> {"doors": {type: {"front": {"at", "rot", "scale"?}, "back": {...}}}}   (the boxes in the door's own frame; front = the door's +z side)
The file is read once and kept (kit/roomdoors.json does not change while the server runs)."""
from . import roomdoors

_answer = None


def doors_route(query, body):
    global _answer
    if _answer is None:
        _answer = {"doors": {t: {"front": e["front"], "back": e["back"]} for t, e in roomdoors.load().get("doors", {}).items()}}
    return 200, _answer


ROUTES = {("GET", "/api/roomdoors"): doors_route}
