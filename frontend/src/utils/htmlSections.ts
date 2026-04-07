/**
 * Parses HTML content into sections delimited by <h2> tags.
 * Same concept as the old MD sections parser but works on HTML.
 */

export interface HtmlSection {
  /** Unique id for React keys */
  id: string;
  /** Section heading text (without tags), empty for preamble */
  title: string;
  /** The raw HTML for this section (including the <h2> tag) */
  html: string;
}

export function parseHtmlToSections(html: string): HtmlSection[] {
  if (!html) return [];

  // Split by <h2> tags — keep the delimiter in the result
  // We split on <h2...> opening tags
  const parts = html.split(/(?=<h2[\s>])/i);
  const sections: HtmlSection[] = [];
  let sectionIdx = 0;

  for (const part of parts) {
    const trimmed = part.trim();
    if (!trimmed) continue;

    // Extract title from <h2> tag if present
    const h2Match = trimmed.match(/^<h2[^>]*>(.*?)<\/h2>/is);
    const title = h2Match ? stripHtmlTags(h2Match[1]).trim() : '';

    sections.push({
      id: `sec-${sectionIdx++}`,
      title,
      html: trimmed,
    });
  }

  return sections;
}

/**
 * Replaces a section's HTML within the full module HTML.
 */
export function replaceSectionHtml(
  fullHtml: string,
  section: HtmlSection,
  newSectionHtml: string,
): string {
  const idx = fullHtml.indexOf(section.html);
  if (idx === -1) return fullHtml;
  return fullHtml.slice(0, idx) + newSectionHtml + fullHtml.slice(idx + section.html.length);
}

/** Strip HTML tags to get plain text */
function stripHtmlTags(html: string): string {
  const tmp = document.createElement('div');
  tmp.innerHTML = html;
  return tmp.textContent || tmp.innerText || '';
}
