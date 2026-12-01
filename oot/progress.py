"""Live steps of a long request, for the page to show while it waits (Play's card, a design decision of 2026-11-18: waiting on Play with no feedback
is bad, so the server reports each step for that menu).

A route returns `Stream(work)` instead of its answer; server.py `call` sends it as NDJSON, one JSON object a line, written as it happens:
  {"step", "state": "start" | "done" | "detail" | "stage" | "skip", "text", "t", ...}     a step's news (t: ms since the request began;
                                                                               stage: a part of the step begins, its name the text: Play's
                                                                               card gives each part a row and a time of its own)
  {"done": true, "status", "result"}                                           the route's answer, last
  {"error", "message", "status", ...}                                          or its refusal (ApiError / StoreError fields), last
Code anywhere under the route calls `say(...)`: without a stream (another route, a test, the build run from the command line) it does nothing,
so it costs one attribute read."""
import json
import sys
import threading
import time
import traceback

_here = threading.local()


def say(step, state="start", text="", **info):
    """news of a step of the request this thread is answering (nothing when no one is listening)"""
    r = getattr(_here, "report", None)
    if r is not None: r(step, state, text, info)


class Stream:
    """the work of a route, run while its steps are sent (server.py: Handler.stream)"""
    def __init__(self, work):
        self.work = work

    def run(self, write):
        """work() on this thread, every say() under it written at once; then its answer or its refusal. A page that went away only stops the
        writing: the work carries on (a Play that was asked for is finished)."""
        t0 = time.perf_counter()
        gone = []

        def send(m):
            if gone: return
            try: write(json.dumps(m) + "\n")
            except OSError: gone.append(True)

        def report(step, state, text, info):
            send(dict(info, step=step, state=state, text=text, t=round((time.perf_counter() - t0) * 1000)))
        _here.report = report
        try:
            status, obj = self.work()
            end = {"done": True, "status": status, "result": obj}
        except Exception as e:
            if isinstance(getattr(e, "status", None), int) and getattr(e, "code", None):      # (ApiError, project.StoreError)
                end = {**(getattr(e, "extra", None) or {}), "error": e.code, "message": getattr(e, "message", str(e)), "status": e.status}
            else:
                sys.stderr.write(f"stream:\n{traceback.format_exc()}")
                end = {"error": "internal", "message": f"{type(e).__name__}: {e}", "status": 500}
        finally:
            _here.report = None
        end["t"] = round((time.perf_counter() - t0) * 1000)
        send(end)
