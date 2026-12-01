// Fetching many small files without losing any (a reported bug, 2026-11-14: the Desert Colossus's statue and
// cliffs were white). An area asks for a few hundred pictures the moment it loads. Sent all at once, the browser drops
// some ("ERR_INSUFFICIENT_RESOURCES") or the server is slow to answer, and a picture that failed once was never asked
// for again: its material stayed plain white. So:
//   - at most `max` requests are out at a time, the rest wait their turn;
//   - a request that fails (the network, a server error, a body that can't be read) is tried again, `tries` times in
//     all, a little later each time; "not found" (400, 404) is an answer, not a failure: no retry;
//   - what comes back is the answer read to the end: {blob, headers}, or null when there is none.
//   makeQueue({max = 8, tries = 4, wait = 250, fetch}) → {get(url) → Promise<{blob, headers} | null>, get pending, get active}
export function makeQueue({ max = 8, tries = 4, wait = 250, fetch: doFetch = (u) => fetch(u) } = {}) {
  let active = 0;
  const waiting = [];
  const turn = () => new Promise((res) => {
    const go = () => { active++; res(() => { active--; const next = waiting.shift(); if (next) next(); }); };
    if (active < max) go(); else waiting.push(go);
  });
  const later = (ms) => new Promise((r) => setTimeout(r, ms));
  async function get(url) {
    for (let i = 0; i < tries; i++) {
      const done = await turn();
      try {
        const r = await doFetch(url);
        if (r.ok) return { blob: await r.blob(), headers: r.headers };
        if (r.status === 400 || r.status === 404) return null;
      } catch (e) { /* (the network, or the body: tried again below) */ } finally { done(); }
      if (i < tries - 1) await later(wait * (i + 1));
    }
    return null;
  }
  return { get, get pending() { return waiting.length; }, get active() { return active; } };
}
