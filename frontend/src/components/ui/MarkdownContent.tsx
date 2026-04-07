import type { ReactNode } from 'react';

/* -- Emoji stripper -- */
function stripEmojis(text: string): string {
  return text.replace(/[\p{Emoji_Presentation}\p{Extended_Pictographic}]/gu, '').replace(/\s{2,}/g, ' ');
}

/* -- Normalize inline markdown into proper block structure -- */
function normalizeMarkdown(text: string): string {
  // Insert \n before numbered list items that appear mid-line (e.g. "...text 1. item")
  let result = text.replace(/([^\n])\s+(\d+\.\s)/g, '$1\n$2');
  // Insert \n before dash bullet items mid-line (e.g. "...text - item")
  // Only handles "- " to avoid ambiguity with * in **bold**
  result = result.replace(/([^\n])\s+(- )/g, '$1\n$2');
  // Insert \n before heading markers mid-line
  result = result.replace(/([^\n])\s+(#{1,3}\s)/g, '$1\n$2');
  return result;
}

/* -- Inline markdown parser -- */
function parseInline(text: string): ReactNode[] {
  const result: ReactNode[] = [];
  let remaining = text;
  let key = 0;

  while (remaining.length > 0) {
    // Bold: **text**
    const boldMatch = remaining.match(/^\*\*(.+?)\*\*/);
    if (boldMatch) {
      result.push(<strong key={key++} className="font-semibold text-ink-900">{parseInline(boldMatch[1])}</strong>);
      remaining = remaining.slice(boldMatch[0].length);
      continue;
    }

    // Italic: *text*
    const italicMatch = remaining.match(/^\*(.+?)\*/);
    if (italicMatch) {
      result.push(<em key={key++}>{parseInline(italicMatch[1])}</em>);
      remaining = remaining.slice(italicMatch[0].length);
      continue;
    }

    // Inline code: `text`
    const codeMatch = remaining.match(/^`(.+?)`/);
    if (codeMatch) {
      result.push(
        <code key={key++} className="text-[13px] bg-canvas-base border border-canvas-border rounded px-1.5 py-0.5 font-mono">
          {codeMatch[1]}
        </code>,
      );
      remaining = remaining.slice(codeMatch[0].length);
      continue;
    }

    // Plain text: consume until next special char
    const nextSpecial = remaining.search(/[*`]/);
    if (nextSpecial === -1) {
      result.push(remaining);
      break;
    }
    if (nextSpecial === 0) {
      // Special char that didn't match a pattern — treat as literal
      result.push(remaining[0]);
      remaining = remaining.slice(1);
    } else {
      result.push(remaining.slice(0, nextSpecial));
      remaining = remaining.slice(nextSpecial);
    }
  }

  return result;
}

/* -- Block-level parser -- */
interface MarkdownContentProps {
  content: string;
  className?: string;
}

export function MarkdownContent({ content, className = '' }: MarkdownContentProps) {
  if (!content) return null;

  const cleaned = normalizeMarkdown(stripEmojis(content));
  const lines = cleaned.split('\n');
  const blocks: ReactNode[] = [];
  let key = 0;

  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();

    // Skip empty lines
    if (!trimmed) {
      i++;
      continue;
    }

    // Heading: # ## ###
    const headingMatch = trimmed.match(/^(#{1,3})\s+(.+)/);
    if (headingMatch) {
      const level = headingMatch[1].length;
      const text = headingMatch[2];
      if (level === 1) {
        blocks.push(<h3 key={key++} className="text-[16px] font-semibold text-ink-900 mt-4 mb-2">{parseInline(text)}</h3>);
      } else if (level === 2) {
        blocks.push(<h4 key={key++} className="text-[15px] font-semibold text-ink-900 mt-3 mb-1.5">{parseInline(text)}</h4>);
      } else {
        blocks.push(<h5 key={key++} className="text-[14px] font-semibold text-ink-900 mt-2 mb-1">{parseInline(text)}</h5>);
      }
      i++;
      continue;
    }

    // Ordered list: 1. item
    if (/^\d+\.\s+/.test(trimmed)) {
      const items: ReactNode[] = [];
      while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
        const itemText = lines[i].trim().replace(/^\d+\.\s+/, '');
        items.push(<li key={key++} className="mb-1">{parseInline(itemText)}</li>);
        i++;
      }
      blocks.push(
        <ol key={key++} className="list-decimal list-outside pl-5 my-2 space-y-0.5">
          {items}
        </ol>,
      );
      continue;
    }

    // Unordered list: - item or * item (but not **bold**)
    if (/^[-*]\s+/.test(trimmed) && !trimmed.startsWith('**')) {
      const items: ReactNode[] = [];
      while (i < lines.length && /^[-*]\s+/.test(lines[i].trim()) && !lines[i].trim().startsWith('**')) {
        const itemText = lines[i].trim().replace(/^[-*]\s+/, '');
        items.push(<li key={key++} className="mb-1">{parseInline(itemText)}</li>);
        i++;
      }
      blocks.push(
        <ul key={key++} className="list-disc list-outside pl-5 my-2 space-y-0.5">
          {items}
        </ul>,
      );
      continue;
    }

    // Blockquote: > text
    if (trimmed.startsWith('> ')) {
      const quoteText = trimmed.slice(2);
      blocks.push(
        <blockquote key={key++} className="border-l-2 border-ink-900 pl-4 my-3 italic text-ink-600">
          {parseInline(quoteText)}
        </blockquote>,
      );
      i++;
      continue;
    }

    // Paragraph: collect consecutive non-special lines
    const paraLines: string[] = [];
    while (
      i < lines.length &&
      lines[i].trim() &&
      !lines[i].trim().match(/^#{1,3}\s/) &&
      !lines[i].trim().match(/^\d+\.\s/) &&
      !(lines[i].trim().match(/^[-*]\s/) && !lines[i].trim().startsWith('**')) &&
      !lines[i].trim().startsWith('> ')
    ) {
      paraLines.push(lines[i].trim());
      i++;
    }
    if (paraLines.length > 0) {
      blocks.push(
        <p key={key++} className="my-1.5">
          {parseInline(paraLines.join(' '))}
        </p>,
      );
    }
  }

  return <div className={`space-y-1 ${className}`}>{blocks}</div>;
}
