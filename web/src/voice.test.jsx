// Component tests for the voice controls (Spec 006). jsdom has no speech APIs, so a browser
// without speech support is the default here; tests that need one install a fake on window.
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { events } from "./api.js";
import App from "./App.jsx";
import Chat from "./Chat.jsx";
import { speakable, voiceFor } from "./speech.js";

const USER = { name: "Asha", email: "a@example.com", diet: "veg", allergens: [], city: "Bengaluru", budget: null };
vi.mock("./api.js", () => ({
  events: vi.fn(),
  get: vi.fn(async (path) => (path === "/api/me" ? USER : { items: [], total: 0 })),
  send: vi.fn(),
  onSignedOut: () => {},
  token: { get: () => "t", set: () => {}, clear: () => {} },
}));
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
  delete window.speechSynthesis;
  delete window.SpeechSynthesisUtterance;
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

test("partial guesses while speaking become one phrase, not a pile of repeats", () => {
  withMic();
  fireEvent.click(screen.getByRole("button", { name: "Speak" }));
  const guess = (...words) => ({ results: words.map((w) => [{ transcript: w }]) });
  act(() => {
    // as Chrome sent them on the live page: each event holds the whole guess so far
    heard.onresult(guess("Some"));
    heard.onresult(guess("Something"));
    heard.onresult(guess("Something spicy"));
    heard.onresult(guess("Something spicy under 300"));
  });
  expect(box().value).toBe(""); // nothing yet: the user is still speaking
  act(() => heard.onend());
  expect(box().value).toBe("Something spicy under 300");
  expect(events).not.toHaveBeenCalled();
});

test("a phrase that arrives in parts keeps every part", () => {
  withMic();
  fireEvent.click(screen.getByRole("button", { name: "Speak" }));
  act(() => {
    heard.onresult({ results: [[{ transcript: "Something spicy" }], [{ transcript: " under 300" }]] });
    heard.onend();
  });
  expect(box().value).toBe("Something spicy under 300");
});

test("a new part in a later event is added to the earlier part", () => {
  withMic();
  fireEvent.click(screen.getByRole("button", { name: "Speak" }));
  act(() => {
    heard.onresult({ resultIndex: 0, results: [[{ transcript: "Something spicy" }]] });
    heard.onresult({ resultIndex: 1, results: [[{ transcript: "Something spicy" }], [{ transcript: "under 300" }]] });
    heard.onend();
  });
  expect(box().value).toBe("Something spicy under 300");
});

test("Send and New chat stop the mic", async () => {
  withMic();
  fireEvent.click(screen.getByRole("button", { name: "Speak" }));
  fireEvent.change(box(), { target: { value: "a dosa" } });
  send();
  expect(heard.abort).toHaveBeenCalledTimes(1);
  expect(screen.getByRole("button", { name: "Speak" })).toBeTruthy();
  await waitFor(() => expect(screen.getByRole("button", { name: "New chat" }).disabled).toBe(false));
  fireEvent.click(screen.getByRole("button", { name: "Speak" }));
  fireEvent.click(screen.getByRole("button", { name: "New chat" }));
  expect(heard.abort).toHaveBeenCalledTimes(1);
  expect(screen.getByRole("button", { name: "Speak" })).toBeTruthy();
});

test("Confirm stops the mic too", async () => {
  const preview = {
    confirmation_id: "p1", stage: "first", restaurant: { name: "Tadka Cafe 73" }, total: 272,
    items: [{ dish_id: "D1815", name: "Kadai Paneer", quantity: 1, line_total: 272 }], eta_minutes: 27,
  }; // fmt: skip
  streams({ event: "done", data: { reply: "Check the card.", tool_calls: [], conversation_id: "c1", preview, open_preview_id: "p1" } });
  withMic();
  fireEvent.change(box(), { target: { value: "kadai paneer" } });
  send();
  const confirm = await screen.findByRole("button", { name: /confirm/i });
  await waitFor(() => expect(confirm.disabled).toBe(false));
  fireEvent.click(screen.getByRole("button", { name: "Speak" }));
  fireEvent.click(confirm);
  expect(heard.abort).toHaveBeenCalledTimes(1);
  expect(screen.getByRole("button", { name: "Speak" })).toBeTruthy();
});

test("words that arrive after Send or New chat are dropped", async () => {
  withMic();
  fireEvent.click(screen.getByRole("button", { name: "Speak" }));
  act(() => heard.onresult({ results: [[{ transcript: "masala dosa" }]] }));
  fireEvent.change(box(), { target: { value: "typed instead" } });
  send(); // the mic is still closing
  act(() => heard.onend());
  expect(box().value).toBe("");
  await waitFor(() => expect(screen.getByRole("button", { name: "New chat" }).disabled).toBe(false));
  fireEvent.click(screen.getByRole("button", { name: "Speak" }));
  act(() => heard.onresult({ results: [[{ transcript: "old words" }]] }));
  fireEvent.click(screen.getByRole("button", { name: "New chat" }));
  act(() => heard.onend());
  expect(box().value).toBe("");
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

// --- story 2: hear Genie's replies -------------------------------------------------------------

let voice; // the fake speechSynthesis
function withSpeaker() {
  voice = { speak: vi.fn(), cancel: vi.fn() };
  window.speechSynthesis = voice;
  window.SpeechSynthesisUtterance = class {
    constructor(text) {
      this.text = text;
    }
  };
}
const toggle = () => screen.getByRole("button", { name: "Read replies aloud" });
const spoken = () => voice.speak.mock.calls.map(([u]) => [u.text, u.lang]);
async function signedIn() {
  render(<App />);
  await screen.findByLabelText("Message Genie");
}
async function ask(words = "a dosa") {
  fireEvent.change(box(), { target: { value: words } });
  send();
  await waitFor(() => expect(screen.getByRole("button", { name: "New chat" }).disabled).toBe(false));
}
function streams(...items) {
  events.mockImplementation(async function* () {
    yield* items;
  });
}

test("without speech output there is no speaker toggle", async () => {
  await signedIn();
  expect(screen.queryByRole("button", { name: "Read replies aloud" })).toBeNull();
});

test("the speaker is off by default and reads nothing", async () => {
  withSpeaker();
  await signedIn();
  expect(toggle().getAttribute("aria-pressed")).toBe("false");
  await ask();
  expect(screen.getByText("ok")).toBeTruthy();
  expect(voice.speak).not.toHaveBeenCalled();
});

test("with the speaker on, the finished reply is read once, never the draft", async () => {
  withSpeaker();
  streams(
    { event: "token", data: { text: "Looking" } },
    { event: "token", data: { text: " for dosa" } },
    { event: "done", data: { reply: "Added Masala Dosa. Total ₹200.", tool_calls: [], conversation_id: "c1" } },
  );
  await signedIn();
  fireEvent.click(toggle());
  expect(toggle().getAttribute("aria-pressed")).toBe("true");
  await ask();
  expect(spoken()).toEqual([["Added Masala Dosa. Total 200 rupees.", "en-IN"]]);
});

test("a turn that fails reads its error text once", async () => {
  withSpeaker();
  streams({ event: "error", data: { error: { message: "Sorry, I could not answer just now." } } });
  await signedIn();
  fireEvent.click(toggle());
  await ask();
  expect(spoken()).toEqual([["Sorry, I could not answer just now.", "en-IN"]]);
});

test.each([
  ["आपका ऑर्डर कन्फर्म हो गया — Kadai Paneer, Tadka Cafe 73 से।", "hi-IN"], // mostly Devanagari
  ["Kadai Paneer add ho gaya, 300 ke andar. Card check karke haan bolo.", "en-IN"], // Hinglish
  ["Added Kadai Paneer (Regular), ₹272.", "en-IN"],
  ["Added पनीर, Tadka Cafe 73, under 300.", "en-IN"], // a Hindi word, mostly Latin letters
  [
    // seen live: a Hindi reply with Latin names and the English preview line code adds
    "मैंने Chaat Hub 1 से Masala Dosa (Combo) (343 rupees) कार्ट में डाल दिया — पहला मैच, और आपके बजट में है। " +
      "कार्ड देखकर हाँ बोलिए। या कहिए: 2 के लिए Masala Dosa (Combo) 286 rupees, 3 के लिए Mysore Masala Dosa " +
      "343 rupees। Preview: total 343 rupees; about 39 minutes. Reply yes or tap Confirm to place it.",
    "hi-IN",
  ],
  ["₹272 🎉", "en-IN"], // no letters
])("the voice for %j is %s", (text, lang) => {
  expect(voiceFor(text)).toBe(lang);
});

test("the reading voice follows the reply's script, not the mic's language", async () => {
  withSpeaker();
  window.webkitSpeechRecognition = FakeRecognition;
  streams({ event: "done", data: { reply: "ऑर्डर तैयार है", tool_calls: [], conversation_id: "c1" } });
  await signedIn();
  fireEvent.click(toggle()); // the mic stays on English (India)
  await ask("haan");
  streams({ event: "done", data: { reply: "Added Kadai Paneer", tool_calls: [], conversation_id: "c1" } });
  fireEvent.change(screen.getByLabelText("Voice language"), { target: { value: "hi-IN" } });
  await ask("haan");
  expect(spoken()).toEqual([["ऑर्डर तैयार है", "hi-IN"], ["Added Kadai Paneer", "en-IN"]]);
});

test("reading stops on Send, the mic, New chat and turning the speaker off", async () => {
  withSpeaker();
  window.webkitSpeechRecognition = FakeRecognition;
  await signedIn();
  fireEvent.click(toggle());
  const stops = () => voice.cancel.mock.calls.length;
  let before = stops();
  await ask();
  expect(stops()).toBeGreaterThan(before); // Send
  before = stops();
  fireEvent.click(screen.getByRole("button", { name: "Speak" }));
  expect(stops()).toBe(before + 1); // mic
  heard.say("hi");
  fireEvent.click(screen.getByRole("button", { name: "New chat" }));
  expect(stops()).toBe(before + 2); // New chat
  fireEvent.click(toggle());
  expect(stops()).toBe(before + 3); // speaker off
});

test("a speaker that throws never leaves the chat busy", async () => {
  withSpeaker();
  voice.speak.mockImplementation(() => {
    throw new Error("synthesis-failed");
  });
  await signedIn();
  fireEvent.click(toggle());
  await ask(); // waits for New chat to be enabled again
  expect(screen.getByRole("button", { name: "Send" })).toBeTruthy();
});

test("a reply that finishes after the chat is gone is not read", async () => {
  withSpeaker();
  let finish;
  events.mockImplementation(async function* () {
    await new Promise((resolve) => (finish = resolve));
    yield { event: "done", data: { reply: "late", tool_calls: [], conversation_id: "c1" } };
  });
  await signedIn();
  fireEvent.click(toggle());
  fireEvent.change(box(), { target: { value: "a dosa" } });
  send();
  await waitFor(() => expect(finish).toBeTypeOf("function"));
  cleanup(); // signed out: the page is gone
  await act(async () => finish());
  expect(voice.speak).not.toHaveBeenCalled();
});

// --- what is read aloud: words, not ids, symbols or emoji -----------------------------------

test.each([
  [
    "Added **Kadai Paneer** — spicy (4/5) and ₹272. Check the card.\n\nPreview: D1815 ×1; total ₹272; about 27 minutes. Reply yes or tap Confirm to place it.",
    "Added Kadai Paneer — spicy (4 out of 5) and 272 rupees. Check the card. Preview: total 272 rupees; about 27 minutes. Reply yes or tap Confirm to place it.",
  ],
  [
    "Placed: order 37b791c6-0c3e-4a43-9a5e-1f2d3c4b5a69, total ₹1,343, arriving in about 39 minutes.",
    "Placed: order, total 1,343 rupees, arriving in about 39 minutes.",
  ],
  ["Placed: order 37b791c6-…, total ₹343.", "Placed: order, total 343 rupees."],
  ["आपका ऑर्डर कन्फर्म हो गया 🎉 Enjoy! 😋👍🏽", "आपका ऑर्डर कन्फर्म हो गया Enjoy!"],
  ["Preview: D0011 ×2, D0410 ×1; total ₹686", "Preview: total 686 rupees"],
  ["I added Kadai Paneer (D1815) to your cart, D0011 x2 too.", "I added Kadai Paneer to your cart, too."],
  ["Order (37b791c6…) is on its way; see order #37b791c6.", "Order is on its way; see order."],
  ["A facade and a decade stay, as does 12345678.", "A facade and a decade stay, as does 12345678."],
  ["Half plate (1/2), by 26/12, rated 4.5/5.", "Half plate (1/2), by 26/12, rated 4.5 out of 5."],
  ["Arriving by 15/5, rated 4/5.", "Arriving by 15/5, rated 4 out of 5."],
  ["Kadai Paneer (D1815), Dal Makhani (D0011) and Naan.", "Kadai Paneer, Dal Makhani and Naan."],
])("reads %j as %j", (text, said) => {
  expect(speakable(text)).toBe(said);
});

test("the cleaned text is what the speaker reads", async () => {
  withSpeaker();
  streams({ event: "done", data: { reply: "Done 🎉 Preview: D1815 ×1; total ₹272", tool_calls: [], conversation_id: "c1" } });
  await signedIn();
  fireEvent.click(toggle());
  await ask();
  expect(spoken()).toEqual([["Done Preview: total 272 rupees", "en-IN"]]);
});

test("with the money line hidden under the card, read-aloud still says the total", async () => {
  withSpeaker();
  const preview = {
    confirmation_id: "p1", stage: "first", restaurant: { name: "Tadka Cafe 73" }, total: 272,
    items: [{ dish_id: "D1815", name: "Kadai Paneer", quantity: 1, line_total: 272 }], eta_minutes: 27,
  }; // fmt: skip
  const reply = "Added Kadai Paneer.\n\nPreview: D1815 ×1; total ₹272; about 27 minutes. Reply yes or tap Confirm to place it.";
  streams({ event: "done", data: { reply, tool_calls: [], conversation_id: "c1", preview, open_preview_id: "p1" } });
  await signedIn();
  fireEvent.click(toggle());
  await ask();
  expect(screen.getByText("Added Kadai Paneer.").textContent).toBe("Added Kadai Paneer.");
  expect(spoken()[0][0]).toContain("total 272 rupees");
});
