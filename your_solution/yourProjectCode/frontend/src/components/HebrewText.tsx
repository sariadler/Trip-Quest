import type { ElementType } from "react";

/** Amounts, dates, times and IDs (Latin letters and digits) inside Hebrew text. */
const ATOM = String.raw`(?:[A-Za-z0-9₪][A-Za-z0-9_₪,.:/-]*[A-Za-z0-9₪]|[A-Za-z0-9₪])`;
// A run of IDs or numbers separated by ", " stays together so its order and commas read naturally.
const LTR_TOKEN = new RegExp(`${ATOM}(?:, ${ATOM})*`, "g");

/** Splits text so that every number, amount or ID is isolated and keeps its own left-to-right direction. */
export function isolateTokens(text: string): { text: string; ltr: boolean }[] {
  const parts: { text: string; ltr: boolean }[] = [];
  let last = 0;
  for (const match of text.matchAll(LTR_TOKEN)) {
    const at = match.index ?? 0;
    if (at > last) parts.push({ text: text.slice(last, at), ltr: false });
    parts.push({ text: match[0], ltr: true });
    last = at + match[0].length;
  }
  if (last < text.length) parts.push({ text: text.slice(last), ltr: false });
  return parts;
}

interface Props {
  text: string;
  as?: ElementType;
  className?: string;
}

/** Original Hebrew text from the project files: right-to-left, with amounts and IDs isolated. */
export function HebrewText({ text, as: Tag = "span", className }: Props) {
  return (
    <Tag className={`he${className ? ` ${className}` : ""}`} lang="he" dir="rtl">
      {isolateTokens(text).map((part, i) =>
        part.ltr ? (
          <bdi key={i} dir="ltr" className="iso">
            {part.text}
          </bdi>
        ) : (
          part.text
        ),
      )}
    </Tag>
  );
}
