/**
 * Parses module markdown into sections delimited by ## headings.
 * Each section contains the heading line + all content until the next ## heading.
 * Content before the first ## is the "preamble" section (title can be empty).
 */

export interface MarkdownSection {
  /** Unique id for React keys */
  id: string;
  /** Section heading text (without ##), empty for preamble */
  title: string;
  /** The raw markdown lines for this section (including the ## heading line) */
  markdown: string;
  /** Line index in the original markdown where this section starts (0-based) */
  startLine: number;
  /** Line index in the original markdown where this section ends (exclusive) */
  endLine: number;
}

export function parseMarkdownToSections(md: string): MarkdownSection[] {
  if (!md) return [];

  const lines = md.split('\n');
  const sections: MarkdownSection[] = [];
  let currentStart = 0;
  let currentTitle = '';
  let sectionIdx = 0;

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];

    // Detect ## heading (but not # or ###)
    if (line.startsWith('## ') && !line.startsWith('### ')) {
      // Flush previous section if there's content
      if (i > currentStart || sectionIdx === 0) {
        if (i > currentStart) {
          sections.push({
            id: `sec-${sectionIdx++}`,
            title: currentTitle,
            markdown: lines.slice(currentStart, i).join('\n'),
            startLine: currentStart,
            endLine: i,
          });
        }
      }

      currentStart = i;
      currentTitle = line.replace(/^##\s*/, '');
    }
  }

  // Flush last section
  if (currentStart < lines.length) {
    sections.push({
      id: `sec-${sectionIdx}`,
      title: currentTitle,
      markdown: lines.slice(currentStart).join('\n'),
      startLine: currentStart,
      endLine: lines.length,
    });
  }

  return sections;
}

/**
 * Replaces a section's markdown within the full module markdown.
 * Uses line ranges for precision.
 */
export function replaceSectionMarkdown(
  fullMarkdown: string,
  section: MarkdownSection,
  newSectionMarkdown: string,
): string {
  const lines = fullMarkdown.split('\n');
  const before = lines.slice(0, section.startLine);
  const after = lines.slice(section.endLine);
  return [...before, ...newSectionMarkdown.split('\n'), ...after].join('\n');
}
