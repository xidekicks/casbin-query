import { createContext, type Dispatch, type SetStateAction } from "react";
import type { Authorizer, Conditions } from "./authorizer.js";

export interface Check {
  action: string;
  type: string;
  objectName: string;
  isAboutObject: boolean;
  object: object | null | undefined;
  isAllowed: boolean;
}

export interface Inspector {
  conditions: Conditions | null | undefined;
  observe(authorizer: Authorizer): Authorizer;
  subscribe(listener: () => void): () => void;
  getChecks(): Check[];
}

export type CreateInspector = (conditions: Conditions | null | undefined) => Inspector;

export interface Inspection {
  inspector: Inspector | undefined;
  setCreateInspector: Dispatch<SetStateAction<CreateInspector | undefined>>;
}

export const InspectionContext = createContext<Inspection | null>(null);
