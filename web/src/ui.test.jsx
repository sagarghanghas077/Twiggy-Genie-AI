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
  token: { get: () => "t", set: () => {}, clear: () => {} },
}));
Element.prototype.scrollIntoView = () => {};

beforeEach(() => {
  events.mockReset();
  get.mockReset();
  send.mockReset();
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
