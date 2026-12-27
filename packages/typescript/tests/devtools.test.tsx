// @vitest-environment jsdom
import { cleanup, fireEvent, render, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import { AuthorizerDevtools as DisabledDevtools } from "../src/devtools/disabled.js";
import { AuthorizerDevtools } from "../src/devtools/index.js";
import { AuthorizerProvider, Can, type Conditions } from "../src/react.js";

const conditions: Conditions = {
  Post: { create: true, update: ["or", ["==", "author_id", 1], ["in", "team.id", [7, 8]]] },
};

afterEach(cleanup);

async function openPanel(page: React.ReactNode, given: Conditions | undefined = conditions) {
  render(
    <AuthorizerProvider conditions={given}>
      {page}
      <AuthorizerDevtools />
    </AuthorizerProvider>,
  );
  const devtools = await waitFor(findDevtools);
  const button = await devtools.findByRole("button", { name: /to fix|[1-9]\d* checked/ });
  fireEvent.click(button);
  const panel = devtools.getByRole("region", { name: "Permission checks" });
  return { label: button.textContent, text: panel.textContent };
}

function findDevtools() {
  const host = document.querySelector("[data-casbin-query-devtools]");
  if (!host?.shadowRoot) {
    throw new Error("the panel is not there yet");
  }
  return within(host.shadowRoot as unknown as HTMLElement);
}

test("the panel shows why a permission was denied", async () => {
  const post = { id: 3, author_id: 2, team: { id: 9 } };
  const { label, text } = await openPanel(
    <Can I="update" a="Post" this={post}>
      edit
    </Can>,
  );
  expect(label).toBe("casbin-query: 1 checked");
  expect(text).toContain("no update Post #3");
  expect(text).toContain("no author_id == 1 but it is 2");
  expect(text).toContain("no team.id in [7, 8] but it is 9");
});

test("the panel points at a field that the object does not have", async () => {
  const { label, text } = await openPanel(
    <Can I="update" a="Post" this={{ id: 3, authorId: 1 }}>
      edit
    </Can>,
  );
  expect(label).toBe("casbin-query: 1 to fix");
  expect(text).toContain('The Post has no "author_id" and no "team.id".');
});

test("the panel points at a condition that the server did not send", async () => {
  const { label, text } = await openPanel(
    <Can I="publish" a="Post">
      publish
    </Can>,
  );
  expect(label).toBe("casbin-query: 1 to fix");
  expect(text).toContain('The server sent no condition for "publish" on "Post".');
});

test("an allowed permission is nothing to fix, even if a field is missing", async () => {
  const { label, text } = await openPanel(
    <Can I="update" a="Post" this={{ id: 3, author_id: 1 }}>
      edit
    </Can>,
  );
  expect(label).toBe("casbin-query: 1 checked");
  expect(text).toContain("yes author_id == 1");
});

test("outside of development, there is no panel", () => {
  const page = render(
    <AuthorizerProvider conditions={conditions}>
      <DisabledDevtools />
    </AuthorizerProvider>,
  );
  expect(page.container.textContent).toBe("");
});
