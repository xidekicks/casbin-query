import type { Value } from "./expression.js";

const MOMENT =
  /^(\d{4}-\d\d-\d\d)(?:[T ](\d\d:\d\d(?::\d\d)?)(?:\.(\d{1,6}))?(Z|[+-]\d\d:\d\d)?)?$/;
const DECIMAL = /^(-?)(\d+)(?:\.(\d{1,60}))?$/;

const READERS = { moment: readMicroseconds, decimal: readScaledInteger };

type Kind = keyof typeof READERS;

export function makeComparable(actual: unknown, expected: Value | Value[]): [unknown, unknown] {
  const kind = findKind(Array.isArray(expected) ? expected[0] : expected);
  if (kind === undefined) {
    return [actual, expected];
  }
  const read = READERS[kind];
  return [
    convertEach(actual, read),
    convertEach(expected, (value) => read((value as Record<Kind, string>)[kind])),
  ];
}

function findKind(value: Value | undefined): Kind | undefined {
  if (typeof value !== "object" || value === null) {
    return undefined;
  }
  return "moment" in value ? "moment" : "decimal";
}

function convertEach(value: unknown, convert: (value: unknown) => unknown): unknown {
  if (value === null) {
    return null;
  }
  return Array.isArray(value) ? value.map(convert) : convert(value);
}

function readMicroseconds(value: unknown): number | undefined {
  const [, day, time = "00:00", fraction = "", zone = "Z"] = MOMENT.exec(String(value)) ?? [];
  const milliseconds = Date.parse(`${day}T${time}${zone}`);
  return Number.isNaN(milliseconds)
    ? undefined
    : milliseconds * 1000 + Number(fraction.padEnd(6, "0"));
}

function readScaledInteger(value: unknown): bigint | undefined {
  const match = DECIMAL.exec(String(value));
  if (match === null) {
    return undefined;
  }
  const [, sign, integer, fraction = ""] = match;
  return BigInt(`${sign}${integer}${fraction.padEnd(60, "0")}`);
}
