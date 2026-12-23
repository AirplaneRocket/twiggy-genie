import { Fragment, ReactNode } from "react";

/** Inline **bold** only. Everything else stays literal text (React escapes it; no HTML is ever injected). */
function inline(text: string, key: string): ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*)/g).map((part, i) =>
    part.startsWith("**") && part.endsWith("**") && part.length > 4 ? (
      <strong key={`${key}-${i}`} className="font-semibold">
        {part.slice(2, -2)}
      </strong>
    ) : (
      <Fragment key={`${key}-${i}`}>{part}</Fragment>
    ),
  );
}

type Block = { kind: "p"; lines: string[] } | { kind: "ul"; items: { depth: number; text: string }[] };

/** A tiny markdown subset for chat replies: paragraphs, "-"/"*"/"1." lists (with nesting), and bold. */
export function Markdown({ text }: { text: string }) {
  const blocks: Block[] = [];
  for (const raw of text.split(/\r?\n/)) {
    const m = raw.match(/^(\s*)(?:[-*•]|\d+[.)])\s+(.*)$/);
    const last = blocks[blocks.length - 1];
    if (m) {
      const item = { depth: Math.min(2, Math.floor(m[1].length / 2)), text: m[2] };
      if (last?.kind === "ul") last.items.push(item);
      else blocks.push({ kind: "ul", items: [item] });
    } else if (!raw.trim()) {
      blocks.push({ kind: "p", lines: [] });
    } else if (last?.kind === "p") {
      last.lines.push(raw);
    } else {
      blocks.push({ kind: "p", lines: [raw] });
    }
  }
  return (
    <>
      {blocks.map((b, i) =>
        b.kind === "ul" ? (
          <ul key={i} className="my-1.5 space-y-0.5">
            {b.items.map((it, j) => (
              <li key={j} className="flex gap-2" style={{ paddingLeft: `${it.depth * 1.1}rem` }}>
                <span aria-hidden className="text-turmeric">
                  •
                </span>
                <span>{inline(it.text, `${i}-${j}`)}</span>
              </li>
            ))}
          </ul>
        ) : b.lines.length ? (
          <p key={i} className="my-1.5">
            {b.lines.map((l, j) => (
              <Fragment key={j}>
                {j > 0 && <br />}
                {inline(l, `${i}-${j}`)}
              </Fragment>
            ))}
          </p>
        ) : null,
      )}
    </>
  );
}
