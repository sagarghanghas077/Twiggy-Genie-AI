// Component tests for the voice controls (Spec 006). jsdom has no speech APIs, so a browser
// without speech support is the default here; tests that need one install a fake on window.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import Chat from "./Chat.jsx";

vi.mock("./api.js", () => ({ events: vi.fn() }));
Element.prototype.scrollIntoView = () => {}; // jsdom has no layout

afterEach(cleanup);

test("the chat renders with its message box", () => {
  render(<Chat onTurn={() => {}} />);
  expect(screen.getByLabelText("Message Genie")).toBeTruthy();
});
