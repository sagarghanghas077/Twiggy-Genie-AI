// Component tests for the voice controls (Spec 006). jsdom has no speech APIs, so a browser
// without speech support is the default here; tests that need one install a fake on window.
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { events } from "./api.js";
import Chat from "./Chat.jsx";

vi.mock("./api.js", () => ({ events: vi.fn() }));
Element.prototype.scrollIntoView = () => {}; // jsdom has no layout

// A fake SpeechRecognition: records what the page asked for; tests fire its events.
let heard; // the last recognition the page started
class FakeRecognition {
  constructor() {
    heard = this;
    this.start = vi.fn();
    this.stop = vi.fn(() => this.onend?.());
    this.abort = vi.fn();
  }
  say(text) {
    act(() => {
      this.onresult?.({ results: [[{ transcript: text }]] });
      this.onend?.();
    });
  }
  fail(error) {
    act(() => {
      this.onerror?.({ error });
      this.onend?.();
    });
  }
}

beforeEach(() => {
  heard = null;
  events.mockReset();
  events.mockImplementation(async function* () {
    yield { event: "done", data: { reply: "ok", tool_calls: [], conversation_id: "c1" } };
  });
});
afterEach(() => {
  cleanup();
  delete window.SpeechRecognition;
  delete window.webkitSpeechRecognition;
});

const box = () => screen.getByLabelText("Message Genie");
const send = () => fireEvent.click(screen.getByRole("button", { name: "Send" }));
function withMic(name = "webkitSpeechRecognition") {
  window[name] = FakeRecognition;
  render(<Chat onTurn={() => {}} />);
}

test("without speech recognition there is no mic or language switch, and typing works", () => {
  render(<Chat onTurn={() => {}} />);
  expect(screen.queryByRole("button", { name: "Speak" })).toBeNull();
  expect(screen.queryByLabelText("Voice language")).toBeNull();
  fireEvent.change(box(), { target: { value: "a dosa" } });
  send();
  expect(events).toHaveBeenCalledTimes(1);
});

test("spoken words go into the box and nothing is sent", () => {
  withMic();
  fireEvent.click(screen.getByRole("button", { name: "Speak" }));
  expect(heard.start).toHaveBeenCalledTimes(1);
  heard.say("something spicy under 300");
  expect(box().value).toBe("something spicy under 300");
  expect(events).not.toHaveBeenCalled();
  expect(screen.getByRole("button", { name: "Speak" })).toBeTruthy(); // listening ended
});

test("spoken words are added after typed text, up to the box limit", () => {
  withMic("SpeechRecognition"); // the unprefixed name works too
  fireEvent.change(box(), { target: { value: "hello" } });
  fireEvent.click(screen.getByRole("button", { name: "Speak" }));
  heard.say("world");
  expect(box().value).toBe("hello world");
  fireEvent.click(screen.getByRole("button", { name: "Speak" }));
  heard.say("x".repeat(2000));
  expect(box().value).toHaveLength(1000);
});

test("the language switch sets the recognition language, English (India) by default", () => {
  withMic();
  fireEvent.click(screen.getByRole("button", { name: "Speak" }));
  expect(heard.lang).toBe("en-IN");
  heard.say("hi");
  fireEvent.change(screen.getByLabelText("Voice language"), { target: { value: "hi-IN" } });
  fireEvent.click(screen.getByRole("button", { name: "Speak" }));
  expect(heard.lang).toBe("hi-IN");
});

test("a spoken haan is sent only by Send, exactly as typed text", () => {
  withMic();
  fireEvent.click(screen.getByRole("button", { name: "Speak" }));
  heard.say("haan");
  expect(events).not.toHaveBeenCalled();
  send();
  expect(events).toHaveBeenCalledTimes(1);
  expect(events).toHaveBeenCalledWith("/api/genie/chat", { message: "haan", conversation_id: undefined });
});

test("a blocked microphone stops listening, shows a note and keeps the text", () => {
  withMic();
  fireEvent.change(box(), { target: { value: "keep me" } });
  fireEvent.click(screen.getByRole("button", { name: "Speak" }));
  heard.fail("not-allowed");
  expect(screen.getByRole("status").textContent).toMatch(/microphone/i);
  expect(box().value).toBe("keep me");
  expect(screen.getByRole("button", { name: "Speak" })).toBeTruthy();
});

test("a mic that fails to start is not left stuck", () => {
  withMic();
  const tap = () => fireEvent.click(screen.getByRole("button", { name: "Speak" }));
  const Original = window.webkitSpeechRecognition;
  window.webkitSpeechRecognition = class extends Original {
    constructor() {
      super();
      this.start = () => {
        throw new Error("InvalidStateError");
      };
    }
  };
  tap();
  expect(screen.getByRole("button", { name: "Speak" }).getAttribute("aria-pressed")).toBe("false");
  expect(screen.getByRole("status").textContent).toMatch(/voice input stopped/i);
});

test("while listening the mic says so and a second tap stops it", () => {
  withMic();
  fireEvent.click(screen.getByRole("button", { name: "Speak" }));
  const stop = screen.getByRole("button", { name: "Stop listening" });
  expect(stop.getAttribute("aria-pressed")).toBe("true");
  fireEvent.click(stop);
  expect(heard.stop).toHaveBeenCalledTimes(1);
  expect(screen.getByRole("button", { name: "Speak" }).getAttribute("aria-pressed")).toBe("false");
});
