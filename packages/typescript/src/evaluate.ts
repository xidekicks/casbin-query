import { makeComparable } from "./exact.js";
import { type Condition, type Expression, isJoined } from "./expression.js";

export type Answer = boolean | undefined;
type Test = (actual: never, expected: never) => boolean;

const TESTS_THAT_ACCEPT_NULL: Record<string, Test> = {
  "==": (actual: unknown, expected: unknown) => actual === expected,
  "!=": (actual: unknown, expected: unknown) => actual !== expected,
  in: (actual: unknown, accepted: unknown[]) => accepted.includes(actual),
  "not in": (actual: unknown, accepted: unknown[]) => !accepted.includes(actual),
};

const TESTS_THAT_NEED_A_VALUE: Record<string, Test> = {
  "<": (actual: number, limit: number) => actual < limit,
  "<=": (actual: number, limit: number) => actual <= limit,
  ">": (actual: number, limit: number) => actual > limit,
  ">=": (actual: number, limit: number) => actual >= limit,
  contains: (actual: unknown[], wanted: unknown) => actual.includes(wanted),
  "not contains": (actual: unknown[], wanted: unknown) => !actual.includes(wanted),
  startswith: (actual: string, prefix: string) => actual.startsWith(prefix),
  "not startswith": (actual: string, prefix: string) => !actual.startsWith(prefix),
};

export function evaluate(expression: Expression, object: unknown): Answer {
  if (typeof expression === "boolean") {
    return expression;
  }
  if (isJoined(expression)) {
    const [operator, ...parts] = expression;
    const answers = parts.map((part) => evaluate(part, object));
    return operator === "and"
      ? pickFirst([false, undefined, true], answers)
      : pickFirst([true, undefined, false], answers);
  }
  return evaluateCondition(expression, object);
}

function pickFirst(inOrder: Answer[], answers: Answer[]): Answer {
  return inOrder.find((answer) => answers.includes(answer));
}

export function evaluateCondition([operator, path, value]: Condition, object: unknown): Answer {
  const [actual, expected] = makeComparable(readPath(object, path), value);
  if (actual === undefined) {
    return undefined;
  }
  const test =
    TESTS_THAT_ACCEPT_NULL[operator] ??
    (actual === null ? undefined : TESTS_THAT_NEED_A_VALUE[operator]);
  return test?.(actual as never, expected as never);
}

export function readPath(object: unknown, path: string): unknown {
  let value = object;
  for (const name of path.split(".")) {
    if (value === null || value === undefined) {
      return undefined;
    }
    value = (value as Record<string, unknown>)[name];
  }
  return value;
}
