import { evaluate } from "./evaluate.js";
import type { Expression } from "./expression.js";

export type Conditions = Record<string, Record<string, Expression>>;

type Question = [action: string, type: string, ...object: [object?: object | null | undefined]];

export interface Authorizer {
  /**
   * Answers whether the user may do something.
   *
   * With an object, it answers for that object. An object that has not loaded yet is a no.
   * Without one, it answers whether there may be any object the user can do it to.
   */
  can(...question: Question): boolean;
  /** The opposite of `can`. */
  cannot(...question: Question): boolean;
}

/** Makes an authorizer from what `get_conditions_for_user` returned on the server. */
export function createAuthorizer(conditions: Conditions | null | undefined): Authorizer {
  function can(...[action, type, ...given]: Question): boolean {
    const expression = conditions?.[type]?.[action] ?? false;
    if (given.length === 0) {
      return expression !== false;
    }
    const [object] = given;
    return isLoaded(object) && evaluate(expression, object) === true;
  }
  return { can, cannot: (...question) => !can(...question) };
}

function isLoaded(object: object | null | undefined): object is object {
  return object !== null && object !== undefined;
}
