// Component tests for the page layout from the design mock ("Twiggy Genie mock.html").
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { events, get, onSignedOut, send } from "./api.js";
import App from "./App.jsx";
import Chat from "./Chat.jsx";
import SignIn from "./SignIn.jsx";

const USER = { name: "Asha", email: "a@example.com", diet: "veg", allergens: [], city: "Bengaluru", budget: null };
const CART = {
  restaurant: { name: "Tadka Cafe 73" },
  items: [{ dish_id: "D1815", name: "Kadai Paneer", quantity: 2, line_total: 544 }],
  total: 544,
  over_budget: false,
};
vi.mock("./api.js", () => ({
  events: vi.fn(),
  get: vi.fn(),
  send: vi.fn(),
  onSignedOut: vi.fn(),
  CHAT: "twiggy_chat",
  token: { get: () => "t", set: () => {}, clear: () => {} },
}));
Element.prototype.scrollIntoView = () => {};

beforeEach(() => {
  sessionStorage.clear();
  events.mockReset();
  get.mockReset();
  send.mockReset();
  send.mockResolvedValue({});
  get.mockImplementation(async (path) => (path === "/api/me" ? USER : { items: [], total: 0 }));
});
afterEach(cleanup);

const ORDER = {
  id: "o1",
  status: "PLACED",
  restaurant: { name: "Tadka Cafe 73" },
  items: [{ dish_id: "D1815", name: "Kadai Paneer", quantity: 1, line_total: 272 }],
  total: 272,
  eta_minutes: 27,
};

test("an example on the empty chat is sent when tapped", () => {
  events.mockImplementation(async function* () {
    yield { event: "done", data: { reply: "ok", tool_calls: [], conversation_id: "c1" } };
  });
  render(<Chat onTurn={() => {}} />);
  fireEvent.change(screen.getByLabelText("Message Genie"), { target: { value: "paneer, no onion" } });
  fireEvent.click(screen.getByRole("button", { name: "a light lunch, no dairy" }));
  expect(screen.getByLabelText("Message Genie").value).toBe("paneer, no onion"); // the draft stays
  expect(events).toHaveBeenCalledWith("/api/genie/chat", { message: "a light lunch, no dairy", conversation_id: undefined });
});

test("a placed order shows one card that follows the live status", async () => {
  let push; // releases the next status event
  events.mockImplementation(async function* (path) {
    if (path === "/api/genie/chat") {
      yield { event: "done", data: { reply: "Placed.", tool_calls: [], conversation_id: "c1", order: ORDER } };
      return;
    }
    for (const status of ["PLACED", "PREPARING", "CANCELLED"]) {
      yield { event: "status", data: { status } };
      await new Promise((r) => (push = r));
    }
  });
  render(<Chat onTurn={() => {}} />);
  fireEvent.change(screen.getByLabelText("Message Genie"), { target: { value: "yes" } });
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
  const card = await screen.findByRole("article", { name: "Your order" });
  expect(within(card).getByText(/Tadka Cafe 73/)).toBeTruthy();
  await waitFor(() => expect(card.querySelector("[aria-current=step]").textContent).toMatch("Order placed."));
  await act(async () => push());
  await waitFor(() => expect(card.querySelector("[aria-current=step]").textContent).toMatch("being prepared"));
  expect(within(card).getByRole("status").textContent).toBe("Your food is being prepared."); // spoken
  await act(async () => push());
  await waitFor(() => expect(card.querySelector(".note.err")?.textContent).toBe("This order was cancelled."));
  expect(within(card).getByRole("status").textContent).toBe("This order was cancelled.");
  expect(screen.getAllByRole("article", { name: "Your order" })).toHaveLength(1); // no extra status lines
});

const PREVIEW = {
  confirmation_id: "cnf_1",
  stage: "first",
  restaurant: { name: "Chaat Hub 1" },
  items: [{ dish_id: "D0018", name: "Masala Dosa", quantity: 1, line_total: 343 }],
  total: 343,
  eta_minutes: 39,
  over_budget: false,
  requires_second_confirmation: false,
};

test("the money line is hidden under a card that shows the same facts, and read aloud", async () => {
  const card = { ...PREVIEW, over_budget: true, over_by: 43, budget: 300 };
  const line = "Preview: D0018 ×1; total ₹343; about 39 minutes. That is ₹43 over your budget of ₹300.";
  events.mockImplementation(async function* () {
    yield { event: "done", data: { reply: `Added a dosa.\n\n${line}`, tool_calls: [], conversation_id: "c1", preview: card, open_preview_id: "cnf_1" } };
  });
  render(<Chat onTurn={() => {}} />);
  fireEvent.change(screen.getByLabelText("Message Genie"), { target: { value: "one dosa" } });
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
  const said = await screen.findByText("Added a dosa.");
  expect(said.textContent).toBe("Added a dosa."); // no ids, no repeated line
  const shownCard = screen.getByRole("article", { name: "Order preview" });
  expect(shownCard.textContent).toContain("₹343");
  expect(shownCard.textContent).toContain("₹43 over your budget of ₹300.");
});

test("the card warns about the second yes, and a reply without a card keeps its text", async () => {
  const card = { ...PREVIEW, total: 2400, requires_second_confirmation: true };
  events.mockImplementation(async function* () {
    yield { event: "done", data: { reply: "Big order.\n\nPreview: D0018 ×7; total ₹2,400.", tool_calls: [], conversation_id: "c1", preview: card, open_preview_id: "cnf_1" } };
  });
  render(<Chat onTurn={() => {}} />);
  fireEvent.change(screen.getByLabelText("Message Genie"), { target: { value: "seven" } });
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
  await screen.findByText("Big order.");
  expect(screen.getByText("Above ₹2,000, Genie asks you to confirm twice.")).toBeTruthy();
  cleanup();
  events.mockImplementation(async function* () {
    yield { event: "done", data: { reply: "Nothing open.\n\nPreview: kept", tool_calls: [], conversation_id: "c1" } };
  });
  render(<Chat onTurn={() => {}} />);
  fireEvent.change(screen.getByLabelText("Message Genie"), { target: { value: "hi" } });
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
  expect((await screen.findByText(/Nothing open\./)).textContent).toContain("Preview: kept");
});

test("a refresh brings the chat back; a reply cut off by it says so", async () => {
  events.mockImplementation(async function* () {
    yield { event: "done", data: { reply: "Added a dosa.", tool_calls: [], conversation_id: "c1", open_preview_id: "cnf_1" } };
  });
  const first = render(<Chat onTurn={() => {}} />);
  fireEvent.change(screen.getByLabelText("Message Genie"), { target: { value: "one dosa" } });
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
  await screen.findByText("Added a dosa.");
  first.unmount(); // the refresh

  render(<Chat onTurn={() => {}} />);
  expect(screen.getByText("one dosa")).toBeTruthy();
  expect(screen.getByText("Added a dosa.")).toBeTruthy();
  events.mockClear();
  fireEvent.change(screen.getByLabelText("Message Genie"), { target: { value: "yes" } });
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
  expect(events).toHaveBeenCalledWith("/api/genie/chat", { message: "yes", conversation_id: "c1" }); // same chat
  await waitFor(() => expect(screen.getAllByText("Added a dosa.")).toHaveLength(2));
  cleanup();

  const saved = JSON.parse(sessionStorage.getItem("twiggy_chat"));
  expect(sessionStorage.getItem("twiggy_chat")).not.toContain('"t"'); // never the token itself
  saved.messages.push({ id: 98, who: "genie", text: "Added 2 dosas, your total is", tools: [], pending: true });
  saved.messages.push({ id: 99, who: "genie", text: "", tools: [], pending: true });
  saved.messages.push({ id: 100, who: "genie", text: "Card.", tools: [], preview: PREVIEW });
  saved.openId = PREVIEW.confirmation_id;
  sessionStorage.setItem("twiggy_chat", JSON.stringify(saved));
  render(<Chat onTurn={() => {}} />);
  const cut = screen.getAllByText(/refreshed before this reply finished.*order may already be placed/);
  expect(cut).toHaveLength(2); // the half-streamed reply too
  expect(cut[0].textContent).toMatch(/^Added 2 dosas, your total is/);
  expect(screen.queryByRole("button", { name: "Confirm and place order" })).toBeNull(); // no Confirm
});

test("a chat saved by another account is never shown", () => {
  const other = { owner: "someone else", conversation: "c9", openId: null };
  other.messages = [{ id: 0, who: "you", text: "secret order", tools: [] }];
  sessionStorage.setItem("twiggy_chat", JSON.stringify(other));
  render(<Chat onTurn={() => {}} />);
  expect(screen.queryByText("secret order")).toBeNull();
});

test("the diet buttons and allergen chips go into the sign-up body", async () => {
  send.mockResolvedValue({ token: "new" });
  const onToken = vi.fn();
  render(<SignIn onToken={onToken} />);
  fireEvent.click(screen.getByRole("button", { name: "Jain" }));
  expect(screen.getByRole("button", { name: "Jain" }).getAttribute("aria-pressed")).toBe("true");
  expect(screen.getByRole("button", { name: "Veg" }).getAttribute("aria-pressed")).toBe("false");
  fireEvent.click(screen.getByRole("button", { name: "Tree nut" }));
  fireEvent.click(screen.getByRole("button", { name: "Get a test token" }));
  await waitFor(() => expect(onToken).toHaveBeenCalledWith("new"));
  expect(send).toHaveBeenCalledWith("/api/eval/token", "POST", {
    diet: "jain", allergens: ["tree_nut"], city: "Bengaluru", budget: null,
  });
});

test("with a token pasted, the main button uses it too, not a new one", () => {
  const onToken = vi.fn();
  render(<SignIn onToken={onToken} />);
  fireEvent.change(screen.getByLabelText("Paste a token you already have"), { target: { value: "abc" } });
  fireEvent.click(screen.getByRole("button", { name: "Use the pasted token" }));
  expect(screen.queryByRole("button", { name: "Get a test token" })).toBeNull();
  expect(onToken).toHaveBeenCalledWith("abc");
  expect(send).not.toHaveBeenCalled();
});

test("a pasted token is used as it is", () => {
  const onToken = vi.fn();
  render(<SignIn onToken={onToken} />);
  fireEvent.change(screen.getByLabelText("Paste a token you already have"), { target: { value: " abc " } });
  fireEvent.click(screen.getByRole("button", { name: "Use this token" }));
  expect(onToken).toHaveBeenCalledWith("abc");
  expect(send).not.toHaveBeenCalled();
});

test("on a phone the cart and profile open in a sheet that closes again", async () => {
  get.mockImplementation(async (path) => (path === "/api/me" ? USER : CART));
  render(<App />);
  const open = await screen.findByRole("button", { name: "Cart: 2" });
  expect(await screen.findByRole("button", { name: /Cart: 2 items/ })).toBeTruthy(); // the bar
  const aside = document.querySelector("aside");
  expect(aside.classList.contains("open")).toBe(false);
  fireEvent.click(open);
  expect(aside.classList.contains("open")).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Close cart and profile" }));
  expect(aside.classList.contains("open")).toBe(false);
  fireEvent.click(open);
  fireEvent.keyDown(document, { key: "Escape" });
  expect(aside.classList.contains("open")).toBe(false);
});

test("signing out clears the cart, so the next account never sees it", async () => {
  get.mockImplementation(async (path) => (path === "/api/me" ? USER : CART));
  render(<App />);
  await screen.findByRole("button", { name: "Cart: 2" });
  fireEvent.click(screen.getAllByRole("button", { name: "Sign out" })[0]);
  expect(send).toHaveBeenCalledWith("/api/auth/logout", "POST"); // the server forgets the token too
  get.mockImplementation((path) => (path === "/api/me" ? Promise.resolve(USER) : new Promise(() => {})));
  fireEvent.change(await screen.findByLabelText("Paste a token you already have"), { target: { value: "b" } });
  fireEvent.click(screen.getByRole("button", { name: "Use this token" }));
  await screen.findByRole("button", { name: "Profile" }); // the next account's page, cart still loading
  expect(screen.queryByRole("button", { name: "Cart: 2" })).toBeNull();
});

test("a cart reply from before sign-out never lands in the next account", async () => {
  let late; // the first account's cart reply, held back
  get.mockImplementation((path) => (path === "/api/me" ? Promise.resolve(USER) : new Promise((r) => (late = r))));
  render(<App />);
  await screen.findByRole("button", { name: "Profile" });
  fireEvent.click(screen.getAllByRole("button", { name: "Sign out" })[0]);
  get.mockImplementation(async (path) => (path === "/api/me" ? USER : { items: [], total: 0 }));
  fireEvent.change(await screen.findByLabelText("Paste a token you already have"), { target: { value: "b" } });
  fireEvent.click(screen.getByRole("button", { name: "Use this token" }));
  await screen.findByText("Empty. Ask Genie for something.");
  await act(async () => late(CART));
  expect(screen.queryByRole("button", { name: "Cart: 2" })).toBeNull();
});

test("a token that expires with the sheet open does not leave it open after signing in", async () => {
  get.mockImplementation(async (path) => (path === "/api/me" ? USER : CART));
  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: "Cart: 2" }));
  act(() => onSignedOut.mock.calls.at(-1)[0]()); // the server said the token is no longer valid
  fireEvent.change(await screen.findByLabelText("Paste a token you already have"), { target: { value: "b" } });
  fireEvent.click(screen.getByRole("button", { name: "Use this token" }));
  await screen.findByRole("button", { name: "Cart: 2" });
  expect(document.querySelector("aside").classList.contains("open")).toBe(false);
});
