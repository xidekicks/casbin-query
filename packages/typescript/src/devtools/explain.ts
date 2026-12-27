import type { Conditions } from "../authorizer.js";
import { type Answer, evaluate, evaluateCondition, readPath } from "../evaluate.js";
import { type Expression, isJoined, type Value } from "../expression.js";
import type { Check } from "../inspection.js";

export type Reason =
  | { kind: "all" | "any"; answer: Answer; parts: Reason[] }
  | { kind: "condition"; answer: Answer; text: string; path: string; actual: unknown }
  | { kind: "note"; answer: Answer; text: string };

export interface Explanation {
  reason: Reason;
  mistake: string | undefined;
}

export function explain(conditions: Conditions | null | undefined, check: Check): Explanation {
  const { action, type, isAboutObject, object, isAllowed } = check;
  if (!conditions) {
    return explainWithNote("The conditions have not loaded yet.", undefined);
  }
  const expression = conditions[type]?.[action];
  if (expression === undefined) {
    const text = `The server sent no condition for "${action}" on "${type}".`;
    return { ...explainWithNote(text, false), mistake: text };
  }
  if (typeof expression === "boolean") {
    return explainWithNote(expression ? "Always allowed." : "Never allowed.", expression);
  }
  if (!isAboutObject) {
    return explainWithNote(`It depends on the ${type}. Some may be allowed.`, isAllowed);
  }
  if (!object) {
    return explainWithNote(`The ${type} has not loaded yet.`, undefined);
  }
  const reason = explainExpression(expression, object);
  const missing = isAllowed ? [] : [...new Set(findMissingPaths(reason))];
  return { reason, mistake: missing.length > 0 ? describeMissing(type, missing) : undefined };
}

function explainWithNote(text: string, answer: Answer): Explanation {
  return { reason: { kind: "note", answer, text }, mistake: undefined };
}

function explainExpression(expression: Expression, object: object): Reason {
  const answer = evaluate(expression, object);
  if (typeof expression === "boolean") {
    return { kind: "note", answer, text: expression ? "Always." : "Never." };
  }
  if (isJoined(expression)) {
    const [operator, ...parts] = expression;
    return {
      kind: operator === "and" ? "all" : "any",
      answer,
      parts: parts.map((part) => explainExpression(part, object)),
    };
  }
  const [operator, path, value] = expression;
  return {
    kind: "condition",
    answer: evaluateCondition(expression, object),
    text: `${path} ${operator} ${describeValue(value)}`,
    path,
    actual: readPath(object, path),
  };
}

function findMissingPaths(reason: Reason): string[] {
  switch (reason.kind) {
    case "all":
    case "any":
      return reason.parts.flatMap(findMissingPaths);
    case "condition":
      return reason.actual === undefined ? [reason.path] : [];
    case "note":
      return [];
  }
}

function describeMissing(type: string, paths: string[]): string {
  return `The ${type} has no ${paths.map((path) => `"${path}"`).join(" and no ")}.`;
}

export function describeValue(value: Value | Value[]): string {
  if (Array.isArray(value)) {
    return `[${value.map(describeValue).join(", ")}]`;
  }
  if (typeof value === "object" && value !== null) {
    return "moment" in value ? value.moment : value.decimal;
  }
  return JSON.stringify(value);
}
