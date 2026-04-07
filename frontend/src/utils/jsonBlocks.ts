import type { DocumentJson, DocumentBlock } from '../types/documentJson';
import type { ContentBlock } from './htmlBlocks';

/**
 * Converts DocumentJson -> ContentBlock[] for LivePreview rendering.
 */
export function documentJsonToBlocks(doc: DocumentJson): ContentBlock[] {
  return doc.blocks.map(block => {
    switch (block.type) {
      case 'heading':
        return {
          id: block.id,
          type: 'heading' as const,
          content: block.html || block.text,
          sourceHtml: `<h${block.level}>${block.html || block.text}</h${block.level}>`,
        };
      case 'paragraph':
        return {
          id: block.id,
          type: 'paragraph' as const,
          content: `<${block.outerTag}>${block.html}</${block.outerTag}>`,
          sourceHtml: `<${block.outerTag}>${block.html}</${block.outerTag}>`,
        };
      case 'callout':
        return {
          id: block.id,
          type: 'callout' as const,
          content: block.html,
          sourceHtml: `<blockquote>${block.html}</blockquote>`,
        };
      case 'figure':
        return {
          id: block.id,
          type: 'figure' as const,
          content: block.src,
          caption: block.caption,
          sourceHtml: `<figure><img src="${block.src}" alt="${block.alt}"><figcaption>${block.caption}</figcaption></figure>`,
        };
      case 'image':
      case 'doc_image':
        return {
          id: block.id,
          type: block.type as ContentBlock['type'],
          content: block.src,
          caption: block.caption,
          sourceHtml: `<figure><img src="${block.src}" alt="${block.alt}"><figcaption>${block.caption}</figcaption></figure>`,
        };
      case 'ai_image':
        return {
          id: block.id,
          type: 'ai_image' as const,
          content: block.src || block.prompt,
          caption: block.caption,
          sourceHtml: '',
          meta: { prompt: block.prompt },
        };
      case 'video':
        return {
          id: block.id,
          type: 'video' as const,
          content: block.url,
          caption: block.caption,
          sourceHtml: '',
        };
      case 'columns':
        return {
          id: block.id,
          type: 'columns' as const,
          content: block.content.join(' | '),
          sourceHtml: '',
          meta: { columns: block.columns, content: block.content },
        };
      case 'quiz_mc':
      case 'quiz_mr':
        return {
          id: block.id,
          type: block.type as ContentBlock['type'],
          content: block.question,
          sourceHtml: '',
          meta: { options: block.options, explanation: block.explanation },
        };
      case 'quiz_tf':
        return {
          id: block.id,
          type: 'quiz_tf' as const,
          content: block.statement,
          sourceHtml: '',
          meta: { correct: block.correct, explanation: block.explanation },
        };
      case 'quiz_open':
        return {
          id: block.id,
          type: 'quiz_open' as const,
          content: block.question,
          sourceHtml: '',
          meta: { rubric: block.rubric },
        };
      case 'quiz_match':
        return {
          id: block.id,
          type: 'quiz_match' as const,
          content: block.pairs.map(p => `${p.left} → ${p.right}`).join(', '),
          sourceHtml: '',
          meta: { pairs: block.pairs },
        };
      case 'quiz_fill':
        return {
          id: block.id,
          type: 'quiz_fill' as const,
          content: block.text,
          sourceHtml: '',
          meta: { gaps: block.gaps },
        };
    }
  });
}

/**
 * Updates a single block immutably in the document JSON.
 */
export function patchBlock(doc: DocumentJson, blockId: string, updates: Partial<DocumentBlock>): DocumentJson {
  return {
    ...doc,
    blocks: doc.blocks.map(block =>
      block.id === blockId ? { ...block, ...updates } as DocumentBlock : block
    ),
  };
}

/**
 * Groups blocks into sections, splitting on heading level <= 2.
 */
export function jsonBlocksToSections(doc: DocumentJson): { id: string; title: string; blockIds: string[] }[] {
  const sections: { id: string; title: string; blockIds: string[] }[] = [];
  let current: { id: string; title: string; blockIds: string[] } | null = null;

  for (const block of doc.blocks) {
    if (block.type === 'heading' && block.level <= 2) {
      current = { id: block.id, title: block.text, blockIds: [block.id] };
      sections.push(current);
    } else if (current) {
      current.blockIds.push(block.id);
    } else {
      current = { id: 'section-default', title: 'Introduzione', blockIds: [block.id] };
      sections.push(current);
    }
  }

  return sections;
}
