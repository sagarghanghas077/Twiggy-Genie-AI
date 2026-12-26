// The browser's network errors reach the user as one plain sentence, never "Failed to fetch".
import { afterEach, expect, test, vi } from "vitest";
import { events, get, OFFLINE } from "./api.js";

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

test("a server refusal keeps its own message", async () => {
  const body = { error: { message: "That email is already registered." } };
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status: 409 })));
  await expect(get("/api/me")).rejects.toThrow("That email is already registered.");
});
