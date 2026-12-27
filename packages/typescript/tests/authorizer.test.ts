import { expect, test } from "vitest";
import { type Conditions, createAuthorizer } from "../src/index.js";
import shared from "./cases.json" with { type: "json" };

test("the browser agrees with the database on every post", () => {
  for (const { conditions, allowed } of shared.cases) {
    const { can } = createAuthorizer(conditions as unknown as Conditions);
    const found = shared.posts.filter((post) => can("read", "Post", post)).map((post) => post.id);
    expect(found, JSON.stringify(conditions)).toEqual(allowed);
  }
});

const { can, cannot } = createAuthorizer({
  Post: {
    create: true,
    update: ["==", "author_id", 1],
    rename: ["!=", "team.locked", true],
    remove: false,
  },
});

test("an object is checked by its own values", () => {
  expect(can("update", "Post", { author_id: 1 })).toBe(true);
  expect(can("update", "Post", { author_id: 2 })).toBe(false);
  expect(can("update", "Post", { author_id: "1" })).toBe(false);
});

test("without an object, the question is whether there may be one", () => {
  expect(can("create", "Post")).toBe(true);
  expect(can("update", "Post")).toBe(true);
  expect(can("remove", "Post")).toBe(false);
});

test("what is not known is not allowed", () => {
  expect(can("update", "Post", undefined)).toBe(false);
  expect(can("update", "Post", null)).toBe(false);
  expect(can("rename", "Post", {})).toBe(false);
  expect(can("rename", "Post", { team: null })).toBe(false);
  expect(can("rename", "Post", { team: {} })).toBe(false);
  expect(can("publish", "Post", {})).toBe(false);
  expect(can("update", "Comment", {})).toBe(false);
  expect(createAuthorizer(undefined).can("create", "Post")).toBe(false);
});

function canRead(condition: Conditions[string][string], object: object): boolean {
  return createAuthorizer({ Post: { read: condition } }).can("read", "Post", object);
}

test("the same moment is equal in every notation, to the microsecond", () => {
  const isNoon: Conditions[string][string] = ["==", "due", { moment: "2026-12-27T12:00:00+09:00" }];
  expect(canRead(isNoon, { due: "2026-12-27T03:00:00Z" })).toBe(true);
  expect(canRead(isNoon, { due: "2026-12-27T03:00:00.000000Z" })).toBe(true);
  expect(canRead(isNoon, { due: "2026-12-27T03:00:00.000001Z" })).toBe(false);
  expect(canRead(["<", "day", { moment: "2026-12-27" }], { day: "2026-12-26" })).toBe(true);
});

test("a decimal is equal as text and as a number, without rounding", () => {
  const isPrice: Conditions[string][string] = ["==", "price", { decimal: "19.90" }];
  expect(canRead(isPrice, { price: "19.9" })).toBe(true);
  expect(canRead(isPrice, { price: 19.9 })).toBe(true);
  expect(canRead(isPrice, { price: "19.900000000000000001" })).toBe(false);
  expect(canRead([">", "price", { decimal: "-0.5" }], { price: "-0.25" })).toBe(true);
});

test("a value that is no date or decimal is not allowed", () => {
  expect(canRead(["!=", "due", { moment: "2026-12-27" }], { due: "tomorrow" })).toBe(false);
  expect(canRead(["!=", "price", { decimal: "1" }], { price: "a lot" })).toBe(false);
});

test("cannot is the opposite of can", () => {
  expect(cannot("create", "Post")).toBe(false);
  expect(cannot("update", "Post", { author_id: 2 })).toBe(true);
  expect(cannot("update", "Post", undefined)).toBe(true);
});

test("an operator from a newer server is not allowed", () => {
  const conditions = { Post: { read: ["matches", "path", "^/a"] } } as unknown as Conditions;
  expect(createAuthorizer(conditions).can("read", "Post", { path: "/a" })).toBe(false);
});
