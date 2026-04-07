/**
 * Parses HTML content into ContentBlocks — same interface as the old MD parser.
 * Uses DOMParser to split HTML into semantic blocks (heading, paragraph, callout, figure).
 */

export interface ContentBlock {
    id: string;
    type: 'heading' | 'paragraph' | 'callout' | 'figure' | 'image' | 'doc_image' | 'ai_image' | 'video' | 'columns' | 'quiz_mc' | 'quiz_mr' | 'quiz_tf' | 'quiz_open' | 'quiz_match' | 'quiz_fill';
    content: string;
    caption?: string;
    /** Original outerHTML of the element — used for find-and-replace in full HTML */
    sourceHtml: string;
    /** Extra metadata for specialized blocks */
    meta?: Record<string, unknown>;
}

export function parseHtmlToBlocks(html: string): ContentBlock[] {
    if (!html) return [];

    const parser = new DOMParser();
    const doc = parser.parseFromString(`<div>${html}</div>`, 'text/html');
    const root = doc.body.firstElementChild;
    if (!root) return [];

    const blocks: ContentBlock[] = [];
    let blockCounter = 0;

    for (const node of Array.from(root.childNodes)) {
        if (node.nodeType === Node.TEXT_NODE) {
            const text = node.textContent?.trim();
            if (text) {
                blocks.push({ id: `blk-${blockCounter++}`, type: 'paragraph', content: text, sourceHtml: text });
            }
            continue;
        }

        if (node.nodeType !== Node.ELEMENT_NODE) continue;
        const el = node as Element;
        const tag = el.tagName.toLowerCase();

        // Headings → heading block (use textContent for display, innerHTML for rich content)
        if (['h1', 'h2', 'h3', 'h4', 'h5', 'h6'].includes(tag)) {
            blocks.push({
                id: `blk-${blockCounter++}`,
                type: 'heading',
                content: el.textContent?.trim() || '',
                sourceHtml: el.outerHTML,
            });
            continue;
        }

        // Blockquote → callout block
        if (tag === 'blockquote') {
            blocks.push({
                id: `blk-${blockCounter++}`,
                type: 'callout',
                content: el.innerHTML.trim(),
                sourceHtml: el.outerHTML,
            });
            continue;
        }

        // Image → figure block
        if (tag === 'img') {
            const src = el.getAttribute('src') || '';
            const alt = el.getAttribute('alt') || '';
            blocks.push({
                id: `blk-${blockCounter++}`,
                type: 'figure',
                content: src,
                caption: alt,
                sourceHtml: el.outerHTML,
            });
            continue;
        }

        // Figure element
        if (tag === 'figure') {
            const img = el.querySelector('img');
            const figcaption = el.querySelector('figcaption');
            blocks.push({
                id: `blk-${blockCounter++}`,
                type: 'figure',
                content: img?.getAttribute('src') || '',
                caption: figcaption?.textContent || img?.getAttribute('alt') || '',
                sourceHtml: el.outerHTML,
            });
            continue;
        }

        // Everything else (p, ul, ol, pre, div, table, etc.) → paragraph block
        // We store the innerHTML so it can be rendered with dangerouslySetInnerHTML
        const innerHTML = el.innerHTML.trim();
        if (innerHTML) {
            blocks.push({
                id: `blk-${blockCounter++}`,
                type: 'paragraph',
                content: el.outerHTML,
                sourceHtml: el.outerHTML,
            });
        }
    }

    return blocks;
}
