import type { Authorizer } from "../authorizer.js";
import type { Check, CreateInspector } from "../inspection.js";

const MOST_CHECKS = 200;

export const createInspector: CreateInspector = (conditions) => {
  const checks = new Map<string, Check>();
  const listeners = new Set<() => void>();
  const nameObject = createObjectNames();
  let latest: Check[] = [];
  let isPublishing = false;

  function record(check: Check): void {
    checks.set(describeCheck(check), check);
    if (checks.size > MOST_CHECKS) {
      checks.delete(checks.keys().next().value as string);
    }
    if (!isPublishing) {
      isPublishing = true;
      setTimeout(publish);
    }
  }

  function publish(): void {
    isPublishing = false;
    latest = [...checks.values()];
    for (const listener of listeners) {
      listener();
    }
  }

  function observe(authorizer: Authorizer): Authorizer {
    const can: Authorizer["can"] = (action, type, ...given) => {
      const isAllowed = authorizer.can(action, type, ...given);
      const isAboutObject = given.length > 0;
      const [object] = given;
      const objectName = isAboutObject ? nameObject(object) : "any";
      record({ action, type, objectName, isAboutObject, object, isAllowed });
      return isAllowed;
    };
    return { can, cannot: (...question) => !can(...question) };
  }

  function subscribe(listener: () => void): () => void {
    listeners.add(listener);
    return () => listeners.delete(listener);
  }

  return { conditions, observe, subscribe, getChecks: () => latest };
};

export function describeCheck({ action, type, objectName, isAboutObject }: Check): string {
  return isAboutObject ? `${action} ${type} ${objectName}` : `${action} any ${type}`;
}

function createObjectNames(): (object: object | null | undefined) => string {
  const numbers = new WeakMap<object, number>();
  let count = 0;
  return (object) => {
    if (!object) {
      return "(not loaded)";
    }
    if ("id" in object) {
      return `#${object.id}`;
    }
    if (!numbers.has(object)) {
      count += 1;
      numbers.set(object, count);
    }
    return `(object ${numbers.get(object)})`;
  };
}
