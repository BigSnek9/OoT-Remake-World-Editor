// Talking to server.py: JSON GET/POST with the session token, and big binary downloads with retries.

let session = null;   // promise of GET /api/session (null token when the server has no such route)
export function getSession(refresh = false) {
  if (!session || refresh) {
    session = fetch("/api/session").then((r) => (r.ok ? r.json() : {})).catch(() => ({}));
  }
  return session;
}

async function errorOf(r) {
  let body = null;
  try { body = await r.json(); } catch (e) { /* not JSON */ }
  const err = new Error((body && body.message) || `${r.status} ${r.statusText}`);
  err.status = r.status;
  err.code = (body && body.error) || "http";
  err.body = body;
  return err;
}

export const api = {
  // GET path -> parsed JSON (null for 204); throws Error {status, code, message, body}
  async get(path, opts = {}) {
    const r = await fetchRetry(path, { signal: opts.signal });
    if (!r.ok) throw await errorOf(r);
    return r.status === 204 ? null : r.json();
  },
  // POST path with a JSON body and the session token -> parsed JSON
  async post(path, body, opts = {}) {
    const s = await getSession();
    const r = await fetch(path, { method: "POST", signal: opts.signal,
      headers: { "Content-Type": "application/json", ...(s.token ? { "X-Editor-Token": s.token } : {}) },
      body: JSON.stringify(body === undefined ? null : body) });
    if (!r.ok) throw await errorOf(r);
    return r.status === 204 ? null : r.json();
  },
  // POST path, its answer a line at a time (oot/progress.py: NDJSON, each step's news, then the answer or the refusal): onLine(news) for each
  // step as it arrives -> the answer; throws as post does. A server from before streams answers in one piece: that is the answer.
  async postStream(path, body, onLine, opts = {}) {
    const s = await getSession();
    const r = await fetch(path, { method: "POST", signal: opts.signal,
      headers: { "Content-Type": "application/json", ...(s.token ? { "X-Editor-Token": s.token } : {}) },
      body: JSON.stringify(body === undefined ? null : body) });
    if (!r.ok) throw await errorOf(r);
    if (!(r.headers.get("Content-Type") || "").includes("ndjson") || !r.body) return r.json();
    const reader = r.body.getReader(), dec = new TextDecoder();
    let buf = "", end = null;
    for (;;) {
      const { value, done } = await reader.read();
      if (value) buf += dec.decode(value, { stream: true });
      for (let i = buf.indexOf("\n"); i >= 0; i = buf.indexOf("\n")) {
        const line = buf.slice(0, i);
        buf = buf.slice(i + 1);
        if (!line.trim()) continue;
        const m = JSON.parse(line);
        if (m.done || m.error) end = m;
        else try { onLine(m); } catch (e) { console.warn("postStream:", e); }
      }
      if (done) break;
    }
    if (!end) { const e = new Error("The editor's server stopped answering: restart the editor and try again."); e.status = 0; e.code = "cut"; throw e; }
    if (end.error) { const e = new Error(end.message || end.error); e.status = end.status; e.code = end.error; e.body = end; throw e; }
    return end.result;
  },
  // GET path -> the binary answer (ArrayBuffer); throws as get does (the server's GET /api/share, a .zmaker file)
  async getBin(path, opts = {}) {
    const r = await fetchRetry(path, { signal: opts.signal });
    if (!r.ok) throw await errorOf(r);
    return r.arrayBuffer();
  },
  // POST path with a JSON body and the session token -> the binary answer (ArrayBuffer)
  async postBin(path, body, opts = {}) {
    const s = await getSession();
    const r = await fetch(path, { method: "POST", signal: opts.signal,
      headers: { "Content-Type": "application/json", ...(s.token ? { "X-Editor-Token": s.token } : {}) },
      body: JSON.stringify(body === undefined ? null : body) });
    if (!r.ok) throw await errorOf(r);
    return r.arrayBuffer();
  },
};

// a response, tried three times (Chrome sometimes drops one: ERR_NO_BUFFER_SPACE). Aborts are not retried.
export async function fetchRetry(url, opts = {}) {
  for (let k = 0; ; k++) {
    try { return await fetch(url, opts); } catch (e) {
      if (e.name === "AbortError" || k >= 2) throw e;
      await new Promise((ok) => setTimeout(ok, 500 * (k + 1)));
    }
  }
}
export const fetchBig = fetchRetry;
