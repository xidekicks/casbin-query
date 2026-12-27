// @vitest-environment jsdom
import { cleanup, render, renderHook, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { AuthorizerProvider, Can, type Conditions, useAuthorizer } from "../src/react.js";

const conditions: Conditions = { Post: { create: true, update: ["==", "author_id", 1] } };
const mine = { author_id: 1 };
const other = { author_id: 2 };

afterEach(cleanup);

test("Can shows its children only for what is allowed", () => {
  render(
    <AuthorizerProvider conditions={conditions}>
      <Can I="create" a="Post">
        new
      </Can>
      <Can I="update" a="Post" this={mine}>
        <button type="button">edit mine</button>
      </Can>
      <Can I="update" a="Post" this={other} fallback={<p>read only</p>}>
        <button type="button">edit other</button>
      </Can>
    </AuthorizerProvider>,
  );
  expect(screen.getAllByRole("button").map((button) => button.textContent)).toEqual(["edit mine"]);
  expect(screen.getByText("read only")).toBeDefined();
});

test("Can hides everything until the conditions and the object have loaded", () => {
  const button = (
    <Can I="update" a="Post" this={undefined}>
      edit
    </Can>
  );
  const page = render(<AuthorizerProvider conditions={undefined}>{button}</AuthorizerProvider>);
  expect(page.container.textContent).toBe("");
  page.rerender(<AuthorizerProvider conditions={conditions}>{button}</AuthorizerProvider>);
  expect(page.container.textContent).toBe("");
});

test("useAuthorizer answers for many objects in one component", () => {
  const { result } = renderHook(useAuthorizer, {
    wrapper: ({ children }) => (
      <AuthorizerProvider conditions={conditions}>{children}</AuthorizerProvider>
    ),
  });
  expect([mine, other].map((post) => result.current.can("update", "Post", post))).toEqual([
    true,
    false,
  ]);
});

test("a missing provider is an error and not a no", () => {
  vi.spyOn(console, "error").mockImplementation(() => {});
  expect(() => renderHook(useAuthorizer)).toThrow("need an <AuthorizerProvider>");
});
