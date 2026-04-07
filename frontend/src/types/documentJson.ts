export interface HeadingBlock {
  id: string;
  type: 'heading';
  level: 1 | 2 | 3 | 4 | 5 | 6;
  text: string;
  html?: string;
}

export interface ParagraphBlock {
  id: string;
  type: 'paragraph';
  html: string;
  outerTag: 'p' | 'ul' | 'ol' | 'pre' | 'table' | 'div';
}

export interface CalloutBlock {
  id: string;
  type: 'callout';
  html: string;
}

export interface FigureBlock {
  id: string;
  type: 'figure';
  src: string;
  caption: string;
  alt: string;
}

export interface ImageBlock {
  id: string;
  type: 'image';
  src: string;
  caption: string;
  alt: string;
}

export interface DocImageBlock {
  id: string;
  type: 'doc_image';
  src: string;
  caption: string;
  alt: string;
}

export interface AiImageBlock {
  id: string;
  type: 'ai_image';
  prompt: string;
  src: string;
  caption: string;
}

export interface VideoBlock {
  id: string;
  type: 'video';
  url: string;
  caption: string;
}

export interface ColumnsBlock {
  id: string;
  type: 'columns';
  columns: number;
  content: string[];
}

/* ── Exercise blocks ── */

export interface MultipleChoiceBlock {
  id: string;
  type: 'quiz_mc';
  question: string;
  options: { text: string; correct: boolean }[];
  explanation: string;
}

export interface MultipleResponseBlock {
  id: string;
  type: 'quiz_mr';
  question: string;
  options: { text: string; correct: boolean }[];
  explanation: string;
}

export interface TrueFalseBlock {
  id: string;
  type: 'quiz_tf';
  statement: string;
  correct: boolean;
  explanation: string;
}

export interface OpenEndedBlock {
  id: string;
  type: 'quiz_open';
  question: string;
  rubric: string;
}

export interface MatchingBlock {
  id: string;
  type: 'quiz_match';
  pairs: { left: string; right: string }[];
}

export interface FillGapBlock {
  id: string;
  type: 'quiz_fill';
  text: string;
  gaps: { position: number; answer: string }[];
}

export type DocumentBlock =
  | HeadingBlock
  | ParagraphBlock
  | CalloutBlock
  | FigureBlock
  | ImageBlock
  | DocImageBlock
  | AiImageBlock
  | VideoBlock
  | ColumnsBlock
  | MultipleChoiceBlock
  | MultipleResponseBlock
  | TrueFalseBlock
  | OpenEndedBlock
  | MatchingBlock
  | FillGapBlock;

export interface DocumentJson {
  version: 1;
  blocks: DocumentBlock[];
}
