export interface ContentBlock {
    id: string;
    type: 'heading' | 'paragraph' | 'callout' | 'figure';
    content: string;
    caption?: string;
}

export function parseMarkdownToBlocks(md: string): ContentBlock[] {
    if (!md) return [];
    const lines = md.split('\n');
    const blocks: ContentBlock[] = [];
    let paragraphBuffer = '';
    let blockCounter = 0;

    const flushParagraph = () => {
        const text = paragraphBuffer.trim();
        if (text) {
            blocks.push({ id: `blk-${blockCounter++}`, type: 'paragraph', content: text });
        }
        paragraphBuffer = '';
    };

    for (const line of lines) {
        if (line.startsWith('# ') || line.startsWith('## ') || line.startsWith('### ')) {
            flushParagraph();
            blocks.push({ id: `blk-${blockCounter++}`, type: 'heading', content: line.replace(/^#+\s*/, '') });
        } else if (line.startsWith('> ')) {
            flushParagraph();
            blocks.push({ id: `blk-${blockCounter++}`, type: 'callout', content: line.replace(/^>\s*/, '') });
        } else if (line.startsWith('![')) {
            flushParagraph();
            const match = line.match(/!\[(.*?)\]\((.*?)\)/);
            if (match) {
                blocks.push({ id: `blk-${blockCounter++}`, type: 'figure', content: match[2], caption: match[1] });
            }
        } else if (line.trim() === '') {
            flushParagraph();
        } else {
            paragraphBuffer += (paragraphBuffer ? '\n' : '') + line;
        }
    }
    flushParagraph();
    return blocks;
}
