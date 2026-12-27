export type Value = string | number | boolean | null;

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
