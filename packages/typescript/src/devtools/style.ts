export const STYLE = `
:host {
  all: initial;
  color-scheme: light dark;
  position: fixed;
  right: 1rem;
  bottom: 1rem;
  z-index: 99999;
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 0.5rem;
  color: CanvasText;
  font: 0.8125rem/1.5 system-ui, sans-serif;
}
button,
section {
  border: 1px solid color-mix(in srgb, CanvasText 25%, Canvas);
  border-radius: 0.5rem;
  background: Canvas;
  color: inherit;
  box-shadow: 0 0.25rem 1rem rgb(0 0 0 / 20%);
}
button {
  min-height: 2.5rem;
  padding: 0 0.875rem;
  font: inherit;
  font-weight: 600;
  cursor: pointer;
}
section {
  box-sizing: border-box;
  width: min(26rem, calc(100vw - 2rem));
  max-height: 60vh;
  overflow: auto;
  padding: 0.5rem 0.875rem;
}
ul {
  margin: 0;
  padding: 0;
  list-style: none;
}
ul ul {
  padding-left: 1rem;
}
summary {
  padding: 0.375rem 0;
  cursor: pointer;
}
code {
  font: 0.75rem/1.5 ui-monospace, monospace;
  overflow-wrap: anywhere;
}
p {
  margin: 0.25rem 0;
}
[data-answer="yes"] {
  color: light-dark(#17692f, #6fd58b);
}
[data-answer="no"] {
  color: light-dark(#a3261b, #ff9c91);
}
[data-answer="unknown"] {
  color: light-dark(#7a5200, #f0c05a);
}
`;
