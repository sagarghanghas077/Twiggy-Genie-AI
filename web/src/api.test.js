// The browser's network errors reach the user as one plain sentence, never "Failed to fetch".
import { afterEach, expect, test, vi } from "vitest";
import { events, get, OFFLINE, onSignedOut, send, token } from "./api.js";

afterEach(() => vi.unstubAllGlobals());

test("offline: a plain message instead of the browser's text", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
  await expect(get("/api/me")).rejects.toThrow(OFFLINE);
  await expect(events("/api/genie/chat", { message: "hi" }).next()).rejects.toThrow(OFFLINE);
});

test("a stop the page asked for stays a stop", async () => {
  const stop = Object.assign(new Error("aborted"), { name: "AbortError" });
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(stop));
  await expect(get("/api/me")).rejects.toBe(stop);
});

test("a late 401 for an old token never signs out the account in use now", async () => {
  const out = vi.fn();
  onSignedOut(out);
  token.set("old");
  let answer;
  vi.stubGlobal("fetch", vi.fn(() => new Promise((r) => (answer = r))));
  const late = send("/api/auth/logout", "POST").catch(() => {});
  token.set("new"); // signed in again before the logout came back
  answer(new Response("{}", { status: 401 }));
  await late;
  expect(token.get()).toBe("new");
  expect(out).not.toHaveBeenCalled();
  token.clear();
});

test("a server refusal keeps its own message", async () => {
  const body = { error: { message: "That email is already registered." } };
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status: 409 })));
  await expect(get("/api/me")).rejects.toThrow("That email is already registered.");
});
