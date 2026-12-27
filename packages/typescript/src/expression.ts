export type Value = string | number | boolean | null | { moment: string } | { decimal: string };

export type Operator =
  | "=="
  | "!="
  | "<"
  | "<="
  | ">"
  | ">="
  | "in"
  | "not in"
  | "contains"
  | "not contains"
  | "startswith"
  | "not startswith";

export type Condition = [operator: Operator, path: string, value: Value | Value[]];

export type Expression = boolean | ["and" | "or", ...Expression[]] | Condition;

export function isJoined(
  expression: Exclude<Expression, boolean>,
): expression is ["and" | "or", ...Expression[]] {
  return expression[0] === "and" || expression[0] === "or";
}
