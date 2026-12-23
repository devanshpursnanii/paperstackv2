import type { ReactNode } from "react";

/** Render the small Markdown subset used in assistant answers without raw HTML. */
function renderInline(text: string): ReactNode[] {
  const tokenPattern = /(\$\$[\s\S]*?\$\$|\$[^$\n]*\$|\\\[[\s\S]*?\\\]|\\\([\s\S]*?\\\)|\*\*[\s\S]+?\*\*|`[^`\n]*`)/g;
  const parts = text.split(tokenPattern);

  return parts.map((part, index) => {
    if (
      (part.startsWith("$$") && part.endsWith("$$")) ||
      (part.startsWith("$") && part.endsWith("$")) ||
      (part.startsWith("\\[") && part.endsWith("\\]")) ||
      (part.startsWith("\\(") && part.endsWith("\\)"))
    ) {
      return <span key={index}>{part}</span>;
    }
    if (part.startsWith("**") && part.endsWith("**")) {
      return <strong key={index}>{renderInline(part.slice(2, -2))}</strong>;
    }
    if (part.startsWith("`") && part.endsWith("`")) {
      return (
        <code key={index} className="rounded bg-gray-200/70 px-1 py-0.5 font-mono text-[0.9em]">
          {part.slice(1, -1)}
        </code>
      );
    }

    return part.split("\n").flatMap((line, lineIndex) =>
      lineIndex === 0
        ? [line]
        : [<br key={`${index}-${lineIndex}`} />, line],
    );
  });
}

function renderSourceLine(text: string, index: number) {
  return (
    <div key={`sources-${index}`} className="mt-4 rounded-lg border border-gray-200 bg-white/70 px-3 py-2 text-xs text-gray-600">
      <span className="mr-1 font-semibold text-gray-700">Sources</span>
      {text ? <span>{renderInline(text)}</span> : null}
    </div>
  );
}

function structurePlainSummary(content: string, intent?: string | null): string {
  if (intent !== "summary" || content.length < 220) return content;
  if (/^(#{1,2}\s|[-*]\s|\d+[.)]\s)/m.test(content)) return content;

  const sourceStart = content.search(/^Sources:\s*/im);
  const answer = sourceStart >= 0 ? content.slice(0, sourceStart).trim() : content.trim();
  const sources = sourceStart >= 0 ? content.slice(sourceStart).trim() : "";
  const sentences = typeof Intl.Segmenter === "function"
    ? Array.from(new Intl.Segmenter(undefined, { granularity: "sentence" }).segment(answer), (item) => item.segment.trim()).filter(Boolean)
    : (answer.match(/[^.!?]+(?:[.!?]+(?=\s|$)|$)/g) ?? [answer]).map((sentence) => sentence.trim()).filter(Boolean);
  if (sentences.length === 0) return content;
  if (sentences.length === 1) {
    return `## Summary\n\n${sentences[0]}${sources ? `\n\n${sources}` : ""}`;
  }

  const keyPoints = sentences.slice(1).map((sentence) => `- ${sentence}`).join("\n");
  return `## Summary\n\n${sentences[0]}\n\n## Key points\n\n${keyPoints}${sources ? `\n\n${sources}` : ""}`;
}

export default function FormattedAnswer({ content, intent }: { content: string; intent?: string | null }) {
  const formattedContent = structurePlainSummary(content, intent);
  const lines = formattedContent.replace(/\r\n?/g, "\n").split("\n");
  const blocks: ReactNode[] = [];
  let paragraph: string[] = [];
  let index = 0;

  const flushParagraph = () => {
    if (paragraph.length === 0) return;
    const text = paragraph.join("\n");
    blocks.push(
      <p key={`p-${index++}`} className="my-2 whitespace-pre-wrap leading-7 first:mt-0">
        {renderInline(text)}
      </p>,
    );
    paragraph = [];
  };

  while (lines.length > 0) {
    const line = lines.shift() ?? "";
    const trimmed = line.trim();
    if (!trimmed) {
      flushParagraph();
      continue;
    }

    const sourceMatch = trimmed.match(/^Sources:\s*(.*)$/i);
    if (sourceMatch) {
      flushParagraph();
      blocks.push(renderSourceLine(sourceMatch[1], index++));
      continue;
    }

    const headingMatch = trimmed.match(/^(#{1,2})\s+(.+)$/);
    if (headingMatch) {
      flushParagraph();
      const level = headingMatch[1].length;
      const Heading = level === 1 ? "h2" : "h3";
      blocks.push(
        <Heading
          key={`h-${index++}`}
          className={`${level === 1 ? "mt-5 text-lg" : "mt-4 text-base"} mb-1.5 font-semibold text-gray-900 first:mt-0`}
        >
          {renderInline(headingMatch[2])}
        </Heading>,
      );
      continue;
    }

    const unorderedMatch = trimmed.match(/^[-*]\s+(.+)$/);
    const orderedMatch = trimmed.match(/^\d+[.)]\s+(.+)$/);
    if (unorderedMatch || orderedMatch) {
      flushParagraph();
      const ordered = Boolean(orderedMatch);
      const items = [orderedMatch?.[1] ?? unorderedMatch?.[1] ?? ""];
      while (lines.length > 0) {
        const next = (lines[0] ?? "").trim();
        const nextMatch = ordered
          ? next.match(/^\d+[.)]\s+(.+)$/)
          : next.match(/^[-*]\s+(.+)$/);
        if (!nextMatch) break;
        items.push(nextMatch[1]);
        lines.shift();
      }
      const List = ordered ? "ol" : "ul";
      blocks.push(
        <List
          key={`list-${index++}`}
          className={`${ordered ? "list-decimal" : "list-disc"} my-2 space-y-1 pl-6 leading-7 marker:text-gray-400`}
        >
          {items.map((item, itemIndex) => (
            <li key={itemIndex} className="pl-1">{renderInline(item)}</li>
          ))}
        </List>,
      );
      continue;
    }

    paragraph.push(line);
  }

  flushParagraph();
  return <div className="break-words">{blocks}</div>;
}
