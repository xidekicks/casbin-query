import { createContext, type ReactNode, useContext, useMemo, useState } from "react";
import { type Authorizer, type Conditions, createAuthorizer } from "./authorizer.js";
import { type CreateInspector, InspectionContext } from "./inspection.js";

export type { Authorizer, Conditions } from "./authorizer.js";

const AuthorizerContext = createContext<Authorizer | null>(null);

export interface AuthorizerProviderProps {
  conditions: Conditions | null | undefined;
  children: ReactNode;
}

/** Gives the conditions of the current user to every `<Can>` and `useAuthorizer` below it. */
export function AuthorizerProvider({ conditions, children }: AuthorizerProviderProps): ReactNode {
  const [createInspector, setCreateInspector] = useState<CreateInspector>();
  const inspector = useMemo(() => createInspector?.(conditions), [createInspector, conditions]);
  const inspection = useMemo(() => ({ inspector, setCreateInspector }), [inspector]);
  const authorizer = useMemo(() => {
    const created = createAuthorizer(conditions);
    return inspector ? inspector.observe(created) : created;
  }, [conditions, inspector]);
  return (
    <InspectionContext.Provider value={inspection}>
      <AuthorizerContext.Provider value={authorizer}>{children}</AuthorizerContext.Provider>
    </InspectionContext.Provider>
  );
}

/** Returns the authorizer of the current user. Until the conditions load, it allows nothing. */
export function useAuthorizer(): Authorizer {
  const authorizer = useContext(AuthorizerContext);
  if (authorizer === null) {
    throw new Error("useAuthorizer and <Can> need an <AuthorizerProvider> above them");
  }
  return authorizer;
}

export interface CanProps {
  I: string;
  a: string;
  this?: object | null | undefined;
  fallback?: ReactNode;
  children: ReactNode;
}

/** Shows its children if the user may do it: `<Can I="update" a="Post" this={post}>`. */
export function Can(props: CanProps): ReactNode {
  const { can } = useAuthorizer();
  const isAllowed = "this" in props ? can(props.I, props.a, props.this) : can(props.I, props.a);
  return isAllowed ? props.children : props.fallback;
}
