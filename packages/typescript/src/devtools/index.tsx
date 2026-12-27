import {
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useId,
  useMemo,
  useState,
  useSyncExternalStore,
} from "react";
import { createPortal } from "react-dom";
import type { Answer } from "../evaluate.js";
import { type Check, InspectionContext, type Inspector } from "../inspection.js";
import { type Explanation, explain, type Reason } from "./explain.js";
import { createInspector, describeCheck } from "./inspector.js";
import { STYLE } from "./style.js";

/** A panel for developers that shows every permission the page asked for, and why it got its answer. */
export function AuthorizerDevtools(): ReactNode {
  const inspection = useContext(InspectionContext);
  if (inspection === null) {
    throw new Error("<AuthorizerDevtools> needs an <AuthorizerProvider> above it");
  }
  const { inspector, setCreateInspector } = inspection;
  useEffect(() => {
    setCreateInspector(() => createInspector);
    return () => setCreateInspector(undefined);
  }, [setCreateInspector]);
  return (
    inspector && (
      <IsolatedFromPageStyles>
        <Panel inspector={inspector} />
      </IsolatedFromPageStyles>
    )
  );
}

function IsolatedFromPageStyles({ children }: { children: ReactNode }): ReactNode {
  const [root, setRoot] = useState<ShadowRoot>();
  const attach = useCallback((host: HTMLElement | null) => {
    setRoot(host?.shadowRoot ?? host?.attachShadow({ mode: "open" }));
  }, []);
  return (
    <div ref={attach} data-casbin-query-devtools="">
      {root &&
        createPortal(
          <>
            <style>{STYLE}</style>
            {children}
          </>,
          root,
        )}
    </div>
  );
}

function Panel({ inspector }: { inspector: Inspector }): ReactNode {
  const [isOpen, setOpen] = useState(false);
  const panelId = useId();
  const checks = useSyncExternalStore(
    inspector.subscribe,
    inspector.getChecks,
    inspector.getChecks,
  );
  const explained = useMemo(
    () =>
      checks
        .map((check) => ({ check, explanation: explain(inspector.conditions, check) }))
        .sort((a, b) => Number(hasMistake(b.explanation)) - Number(hasMistake(a.explanation))),
    [checks, inspector],
  );
  const mistakes = explained.filter(({ explanation }) => hasMistake(explanation)).length;
  return (
    <>
      {isOpen && (
        <section id={panelId} aria-label="Permission checks">
          <ul>
            {explained.map(({ check, explanation }) => (
              <CheckRow key={describeCheck(check)} check={check} explanation={explanation} />
            ))}
          </ul>
          {explained.length === 0 && <p>This page has not asked for a permission yet.</p>}
        </section>
      )}
      <button
        type="button"
        aria-expanded={isOpen}
        aria-controls={panelId}
        onClick={() => setOpen(!isOpen)}
      >
        casbin-query: {mistakes > 0 ? `${mistakes} to fix` : `${checks.length} checked`}
      </button>
    </>
  );
}

function hasMistake({ mistake }: Explanation): boolean {
  return mistake !== undefined;
}

function CheckRow({ check, explanation }: { check: Check; explanation: Explanation }): ReactNode {
  const { reason, mistake } = explanation;
  return (
    <li>
      <details open={mistake !== undefined}>
        <summary>
          <Mark answer={check.isAllowed} /> {describeCheck(check)}
        </summary>
        {mistake && <p data-answer="unknown">{mistake}</p>}
        {!(mistake && reason.kind === "note") && (
          <ul>
            <ReasonRow reason={reason} />
          </ul>
        )}
      </details>
    </li>
  );
}

function ReasonRow({ reason }: { reason: Reason }): ReactNode {
  switch (reason.kind) {
    case "all":
    case "any":
      return (
        <li>
          <Mark answer={reason.answer} /> {reason.kind} of these
          <ul>
            {reason.parts.map((part) => (
              <ReasonRow key={JSON.stringify(part)} reason={part} />
            ))}
          </ul>
        </li>
      );
    case "condition":
      return (
        <li>
          <Mark answer={reason.answer} /> <code>{reason.text}</code>
          {reason.answer !== true && <> but it is {describeActual(reason.actual)}</>}
        </li>
      );
    case "note":
      return (
        <li>
          <Mark answer={reason.answer} /> {reason.text}
        </li>
      );
  }
}

function describeActual(actual: unknown): ReactNode {
  return actual === undefined ? "missing" : <code>{JSON.stringify(actual)}</code>;
}

function Mark({ answer }: { answer: Answer }): ReactNode {
  const word = answer === undefined ? "unknown" : answer ? "yes" : "no";
  return <strong data-answer={word}>{word}</strong>;
}
