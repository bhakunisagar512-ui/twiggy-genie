// @vitest-environment jsdom
import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ChatPage } from "@/features/chat/ChatPage";
import { ErrorBoundary } from "@/components/ErrorBoundary";
import type { ChatMessage } from "@/types";

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

const chatWith = (messages: ChatMessage[]) =>
  ({ messages, conversationId: null, busy: false, error: null, send: vi.fn(), load: vi.fn(), reset: vi.fn() }) as any;
const msg = (role: "user" | "assistant", text: string): ChatMessage => ({ id: text, role, text, trace: [] });

describe("ChatPage auto-scroll effect", () => {
  it("does not crash when scrollIntoView() returns a Promise (current Chromium) and messages update", () => {
    // Regression: the effect used to `return end.current?.scrollIntoView(...)`; React treated the Promise as a
    // cleanup function and threw "n is not a function" on the next update, blanking the screen.
    const scroll = vi.fn(() => Promise.resolve());
    Element.prototype.scrollIntoView = scroll as any;
    const errors = vi.spyOn(console, "error").mockImplementation(() => {});
    const { rerender, container } = render(<ChatPage chat={chatWith([])} />);
    expect(() => rerender(<ChatPage chat={chatWith([msg("user", "egg biryani"), msg("assistant", "")])} />)).not.toThrow();
    expect(() => rerender(<ChatPage chat={chatWith([msg("user", "egg biryani"), msg("assistant", "Here you go")])} />)).not.toThrow();
    expect(scroll).toHaveBeenCalledTimes(3);
    expect(container.textContent).toContain("Here you go");
    // React warns when an effect returns a non-function; there must be no such warning
    expect(errors.mock.calls.flat().join(" ")).not.toMatch(/must not return anything besides a function/);
  });

  it("still works when scrollIntoView returns undefined (older browsers)", () => {
    Element.prototype.scrollIntoView = vi.fn() as any;
    const { rerender } = render(<ChatPage chat={chatWith([])} />);
    expect(() => rerender(<ChatPage chat={chatWith([msg("user", "hi")])} />)).not.toThrow();
  });
});

describe("ErrorBoundary", () => {
  it("shows a fallback instead of a blank page when a child throws", () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    const Boom = () => { throw new Error("boom"); };
    const { getByRole } = render(<ErrorBoundary><Boom /></ErrorBoundary>);
    expect(getByRole("alert").textContent).toContain("Something went wrong");
  });
  it("renders children normally", () => {
    const { getByText } = render(<ErrorBoundary><p>ok</p></ErrorBoundary>);
    expect(getByText("ok")).toBeTruthy();
  });
});
