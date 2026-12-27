// Talks to the API. The token lives only in this browser's localStorage (FR-018).
const KEY = "twiggy_token";
export const CHAT = "twiggy_chat"; // this tab's chat, kept across a refresh

export const token = {
  get: () => localStorage.getItem(KEY),
  set: (t) => localStorage.setItem(KEY, t),
  clear: () => {
    localStorage.removeItem(KEY);
    sessionStorage.removeItem(CHAT); // the next account never sees this chat
  },
};

export const OFFLINE = "Can't reach Twiggy right now. Check your connection and try again.";

// The browser's own network errors ("Failed to fetch") become one plain sentence.
async function reach(work) {
  try {
    return await work();
  } catch (err) {
    if (err.name === "AbortError") throw err;
    throw new Error(OFFLINE);
  }
}

let signedOut = () => {};
export function onSignedOut(fn) {
  signedOut = fn;
}

async function call(path, { method = "GET", body, accept, signal } = {}) {
  const headers = {};
  const t = token.get();
  if (t) headers.Authorization = `Bearer ${t}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (accept) headers.Accept = accept;
  const r = await reach(() =>
    fetch(path, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
    }),
  );
  if (r.status === 401 && t && token.get() === t) {
    // invalid or expired: back to sign-in (Story 5 scenario 3). Only if this token is still the
    // one in use: a late answer for an old token (a logout, say) never signs out the next account
    token.clear();
    signedOut();
  }
  if (!r.ok) {
    const e = await r.json().catch(() => ({}));
    throw Object.assign(new Error(e.error?.message || `The server answered ${r.status}.`), {
      status: r.status,
    });
  }
  return r;
}

export const get = (path) => call(path).then((r) => r.json());
export const send = (path, method, body) => call(path, { method, body }).then((r) => r.json());

// Server-Sent Events over fetch, since EventSource cannot send a token header or a body.
export async function* events(path, body, signal) {
  const r = await call(path, {
    method: body ? "POST" : "GET",
    body: body ?? undefined,
    accept: "text/event-stream",
    signal,
  });
  const reader = r.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reach(() => reader.read());
    if (done) return;
    buffer += value;
    let end;
    while ((end = buffer.indexOf("\n\n")) >= 0) {
      const block = buffer.slice(0, end);
      buffer = buffer.slice(end + 2);
      let event = "message";
      let data = "";
      for (const line of block.split("\n")) {
        if (line.startsWith("event: ")) event = line.slice(7);
        else if (line.startsWith("data: ")) data += line.slice(6);
      }
      if (data) yield { event, data: JSON.parse(data) }; // a comment or keep-alive has none
    }
  }
}
