import { useState, useCallback, useMemo, Fragment } from 'react';
import { SectionGroup } from './SectionGroup.tsx';
import { SectionAIInput } from './SectionAIInput.tsx';
import { InlineBlockEditor } from './InlineBlockEditor.tsx';
import { BlockHoverHandle } from './BlockHoverHandle.tsx';
import { BlockInsertLine } from './BlockInsertLine.tsx';
import { BlockApprovalOverlay } from './BlockApprovalOverlay.tsx';
import type { BlockType } from './BlockInsertMenu.tsx';
import { Image, Sparkles, Play, CircleDot, CheckSquare, ToggleLeft, MessageSquare, Link2, PenLine, Upload } from 'lucide-react';
import { parseHtmlToBlocks } from '../../utils/htmlBlocks.ts';
import { parseHtmlToSections } from '../../utils/htmlSections.ts';
import { documentJsonToBlocks } from '../../utils/jsonBlocks.ts';

import type { ContentBlock } from '../../utils/htmlBlocks.ts';
import type { HtmlSection } from '../../utils/htmlSections.ts';
import type { DocumentJson } from '../../types/documentJson.ts';
import type { BlockAction } from './BlockHoverHandle.tsx';

export interface LivePreviewProps {
    contentHtml: string;
    contentJson?: DocumentJson;
    onSaveBlockEdit: (blockId: string, newHtml: string) => void;
    onAISubmitSection: (sectionId: string, instructions: string) => void;
    onSectionSelect?: (sectionId: string, sectionTitle: string) => void;
    onAIRewriteSelection?: (selectedText: string, instructions: string) => void;
    onBlockAction?: (blockId: string, action: BlockAction) => void;
    onAddBlock?: (blockType: BlockType, afterBlockId?: string) => void;
    onUpdateBlock?: (blockId: string, updates: Record<string, unknown>) => void;
    isAIRewriting?: boolean;
    pendingBlockIds?: Set<string>;
    onApprovePending?: (blockId: string) => void;
    onRejectPending?: (blockId: string) => void;
}

/* ── Helper: YouTube/Vimeo URL → embed URL ── */
function getVideoEmbedUrl(url: string): string | null {
    if (!url) return null;
    // YouTube
    const ytMatch = url.match(/(?:youtube\.com\/watch\?v=|youtu\.be\/|youtube\.com\/embed\/)([a-zA-Z0-9_-]{11})/);
    if (ytMatch) return `https://www.youtube.com/embed/${ytMatch[1]}`;
    // Vimeo
    const vimeoMatch = url.match(/vimeo\.com\/(\d+)/);
    if (vimeoMatch) return `https://player.vimeo.com/video/${vimeoMatch[1]}`;
    return null;
}

/* ── Helper: map blocks to their sections ── */
function buildSectionBlockMap(blocks: ContentBlock[], sections: HtmlSection[]): Map<string, ContentBlock[]> {
    const map = new Map<string, ContentBlock[]>();
    if (sections.length === 0) return map;

    let sectionIdx = 0;

    for (const section of sections) {
        map.set(section.id, []);
    }

    for (const block of blocks) {
        if (block.type === 'heading') {
            const matchIdx = sections.findIndex(
                (s, i) => i >= sectionIdx && s.title === block.content,
            );
            if (matchIdx >= 0 && matchIdx !== sectionIdx) {
                sectionIdx = matchIdx;
            }
        }

        const currentSection = sections[sectionIdx];
        if (currentSection) {
            map.get(currentSection.id)!.push(block);
        }
    }

    return map;
}

/* ── Render a single block ── */
function renderBlock(
    block: ContentBlock,
    sectionIndex: number,
    section: HtmlSection,
    onSaveBlockEdit: LivePreviewProps['onSaveBlockEdit'],
    onBlockAction: LivePreviewProps['onBlockAction'],
    onAIRewriteSelection: LivePreviewProps['onAIRewriteSelection'],
    handleHeadingClick: (sectionId: string, sectionTitle: string) => void,
    onUpdateBlock?: LivePreviewProps['onUpdateBlock'],
    isAIRewriting?: boolean,
    pendingBlockIds?: Set<string>,
    onApprovePending?: (blockId: string) => void,
    onRejectPending?: (blockId: string) => void,
) {
    const isPending = pendingBlockIds?.has(block.id) ?? false;
    if (block.type === 'heading') {
        return (
            <div className={`${sectionIndex === 0 ? 'mb-16' : 'mt-20 mb-16'} text-center group relative ${isPending ? 'ring-2 ring-amber-400/60 bg-amber-50/30 rounded-xl p-2' : ''}`}>
                {onBlockAction && <BlockHoverHandle blockId={block.id} onAction={onBlockAction} />}
                {isPending && onApprovePending && onRejectPending && <BlockApprovalOverlay onApprove={() => onApprovePending(block.id)} onReject={() => onRejectPending(block.id)} />}
                <div onClick={() => handleHeadingClick(section.id, section.title)}>
                    <InlineBlockEditor
                        blockId={block.id}
                        html={block.content}
                        editorClass="text-center font-editorial text-[2.5rem] leading-tight text-ink-900 font-light"
                        isHeading
                        onBlurSave={onSaveBlockEdit}
                    />
                </div>
            </div>
        );
    }

    if (block.type === 'callout') {
        return (
            <div className={`border-l border-ink-900 pl-6 py-2 my-10 group relative ${isPending ? 'ring-2 ring-amber-400/60 bg-amber-50/30 rounded-xl p-2' : ''}`}>
                {onBlockAction && <BlockHoverHandle blockId={block.id} onAction={onBlockAction} />}
                {isPending && onApprovePending && onRejectPending && <BlockApprovalOverlay onApprove={() => onApprovePending(block.id)} onReject={() => onRejectPending(block.id)} />}
                <InlineBlockEditor
                    blockId={block.id}
                    html={block.content}
                    editorClass="font-editorial italic text-xl text-ink-900"
                    onBlurSave={onSaveBlockEdit}
                    onAIRewrite={onAIRewriteSelection}
                    isAILoading={isAIRewriting}
                />
            </div>
        );
    }

    if (block.type === 'figure') {
        return (
            <div className={`my-16 group relative ${isPending ? 'ring-2 ring-amber-400/60 bg-amber-50/30 rounded-xl p-2' : ''}`}>
                {isPending && onApprovePending && onRejectPending && <BlockApprovalOverlay onApprove={() => onApprovePending(block.id)} onReject={() => onRejectPending(block.id)} />}
                <figure className="m-0 p-0">
                    <div className="w-full bg-canvas-base rounded-2xl p-10 flex items-center justify-center mb-4 border border-canvas-border/50">
                        <svg viewBox="0 0 100 100" className="w-48 h-auto opacity-30" fill="none" stroke="#111111" strokeWidth="1">
                            <rect x="10" y="10" width="80" height="80" />
                            <path d="M50 10 v80" strokeDasharray="2 2" />
                            <path d="M10 50 h80" />
                            <circle cx="80" cy="20" r="3" fill="#111111" />
                            <circle cx="20" cy="80" r="3" fill="#111111" />
                        </svg>
                    </div>
                    <figcaption className="font-sans text-[12px] text-ink-400 flex justify-between items-start">
                        <span>{block.caption}</span>
                        <span className="flex items-center gap-1.5">
                            <span className="w-1.5 h-1.5 rounded-full bg-ink-900 opacity-50" /> Vision AI Parsed
                        </span>
                    </figcaption>
                </figure>
            </div>
        );
    }

    if (block.type === 'image' || block.type === 'doc_image') {
        const hasSrc = block.content && block.content !== '';
        const handleFileUpload = (e: React.ChangeEvent<HTMLInputElement>) => {
            const file = e.target.files?.[0];
            if (!file || !onUpdateBlock) return;
            const reader = new FileReader();
            reader.onload = () => {
                if (typeof reader.result === 'string') {
                    onUpdateBlock(block.id, { src: reader.result });
                }
            };
            reader.readAsDataURL(file);
        };
        return (
            <div className={`my-10 group relative ${isPending ? 'ring-2 ring-amber-400/60 bg-amber-50/30 rounded-xl p-2' : ''}`}>
                {onBlockAction && <BlockHoverHandle blockId={block.id} onAction={onBlockAction} />}
                {isPending && onApprovePending && onRejectPending && <BlockApprovalOverlay onApprove={() => onApprovePending(block.id)} onReject={() => onRejectPending(block.id)} />}
                {hasSrc ? (
                    <figure className="m-0 p-0">
                        <img src={block.content} alt={block.caption || ''} className="w-full rounded-2xl" />
                        {block.caption && <figcaption className="text-[12px] text-ink-400 mt-2 font-sans">{block.caption}</figcaption>}
                    </figure>
                ) : (
                    <div className="w-full bg-canvas-base rounded-2xl border border-dashed border-canvas-border flex flex-col items-center justify-center py-12 px-6 gap-3">
                        <Image size={28} className="text-ink-300" />
                        <span className="text-[13px] text-ink-400 font-sans">
                            {block.type === 'doc_image' ? 'Scegli un\'immagine dal documento' : 'Inserisci un\'immagine'}
                        </span>
                        <div className="flex items-center gap-3 mt-1">
                            <label className="cursor-pointer px-4 py-2 text-[12px] font-medium rounded-lg bg-ink-900 text-white hover:opacity-90 spring-transition font-sans flex items-center gap-2">
                                <Upload size={14} />
                                Scegli file
                                <input type="file" accept="image/*" className="hidden" onChange={handleFileUpload} />
                            </label>
                            <span className="text-[11px] text-ink-400 font-sans">oppure</span>
                        </div>
                        <input
                            type="text"
                            placeholder="URL immagine..."
                            className="w-full max-w-sm text-[13px] px-3 py-2 border border-canvas-border rounded-lg bg-white text-ink-900 placeholder-ink-400 outline-none font-sans"
                            onKeyDown={(e) => {
                                if (e.key === 'Enter') {
                                    const url = (e.target as HTMLInputElement).value.trim();
                                    if (url && onUpdateBlock) onUpdateBlock(block.id, { src: url });
                                }
                            }}
                        />
                    </div>
                )}
            </div>
        );
    }

    if (block.type === 'ai_image') {
        return (
            <div className={`my-10 group relative ${isPending ? 'ring-2 ring-amber-400/60 bg-amber-50/30 rounded-xl p-2' : ''}`}>
                {onBlockAction && <BlockHoverHandle blockId={block.id} onAction={onBlockAction} />}
                {isPending && onApprovePending && onRejectPending && <BlockApprovalOverlay onApprove={() => onApprovePending(block.id)} onReject={() => onRejectPending(block.id)} />}
                <div className="w-full bg-canvas-base rounded-2xl border border-dashed border-canvas-border flex flex-col items-center justify-center py-12 px-6 gap-3">
                    <Sparkles size={28} className="text-ink-300" />
                    <span className="text-[13px] text-ink-400 font-sans">Genera un'immagine con l'AI</span>
                    <input type="text" placeholder="Descrivi l'immagine..." className="mt-1 w-full max-w-sm text-[13px] px-3 py-2 border border-canvas-border rounded-lg bg-white text-ink-900 placeholder-ink-400 outline-none font-sans" />
                    <button className="mt-1 px-4 py-1.5 text-[12px] font-medium rounded-lg bg-ink-900 text-white hover:opacity-90 spring-transition font-sans">Genera</button>
                </div>
            </div>
        );
    }

    if (block.type === 'video') {
        const videoUrl = block.content || '';
        const embedUrl = getVideoEmbedUrl(videoUrl);
        return (
            <div className={`my-10 group relative ${isPending ? 'ring-2 ring-amber-400/60 bg-amber-50/30 rounded-xl p-2' : ''}`}>
                {onBlockAction && <BlockHoverHandle blockId={block.id} onAction={onBlockAction} />}
                {isPending && onApprovePending && onRejectPending && <BlockApprovalOverlay onApprove={() => onApprovePending(block.id)} onReject={() => onRejectPending(block.id)} />}
                {embedUrl ? (
                    <div className="w-full aspect-video rounded-2xl overflow-hidden bg-ink-900">
                        <iframe src={embedUrl} className="w-full h-full" allow="autoplay; encrypted-media" allowFullScreen />
                    </div>
                ) : (
                    <div className="w-full bg-canvas-base rounded-2xl border border-dashed border-canvas-border flex flex-col items-center justify-center py-12 px-6 gap-3">
                        <Play size={28} className="text-ink-300" />
                        <span className="text-[13px] text-ink-400 font-sans">Embed video</span>
                        <input
                            type="text"
                            placeholder="URL YouTube o Vimeo..."
                            defaultValue={videoUrl}
                            className="mt-1 w-full max-w-sm text-[13px] px-3 py-2 border border-canvas-border rounded-lg bg-white text-ink-900 placeholder-ink-400 outline-none font-sans"
                            onKeyDown={(e) => {
                                if (e.key === 'Enter') {
                                    const url = (e.target as HTMLInputElement).value.trim();
                                    if (url && onUpdateBlock) onUpdateBlock(block.id, { url });
                                }
                            }}
                        />
                    </div>
                )}
            </div>
        );
    }

    if (block.type === 'columns') {
        const cols = (block.meta?.content as string[]) || ['', ''];
        return (
            <div className={`my-10 group relative ${isPending ? 'ring-2 ring-amber-400/60 bg-amber-50/30 rounded-xl p-2' : ''}`}>
                {onBlockAction && <BlockHoverHandle blockId={block.id} onAction={onBlockAction} />}
                {isPending && onApprovePending && onRejectPending && <BlockApprovalOverlay onApprove={() => onApprovePending(block.id)} onReject={() => onRejectPending(block.id)} />}
                <div className={`grid gap-4 ${cols.length === 3 ? 'grid-cols-3' : 'grid-cols-2'}`}>
                    {cols.map((col, i) => (
                        <div key={i} className="bg-canvas-base rounded-xl border border-dashed border-canvas-border p-4 min-h-[120px]">
                            <div
                                contentEditable
                                suppressContentEditableWarning
                                dangerouslySetInnerHTML={{ __html: col || `Colonna ${i + 1}` }}
                                className="w-full min-h-[100px] text-[14px] text-ink-600 font-sans bg-transparent outline-none [&_strong]:font-semibold [&_strong]:text-ink-900"
                                onBlur={(e) => {
                                    if (!onUpdateBlock) return;
                                    const newCols = [...cols];
                                    newCols[i] = e.currentTarget.innerHTML;
                                    onUpdateBlock(block.id, { content: newCols });
                                }}
                            />
                        </div>
                    ))}
                </div>
            </div>
        );
    }

    if (block.type === 'quiz_mc' || block.type === 'quiz_mr') {
        const options = (block.meta?.options as { text: string; correct: boolean }[]) || [];
        const Icon = block.type === 'quiz_mc' ? CircleDot : CheckSquare;
        return (
            <div className={`my-10 group relative ${isPending ? 'ring-2 ring-amber-400/60 bg-amber-50/30 rounded-xl p-2' : ''}`}>
                {onBlockAction && <BlockHoverHandle blockId={block.id} onAction={onBlockAction} />}
                {isPending && onApprovePending && onRejectPending && <BlockApprovalOverlay onApprove={() => onApprovePending(block.id)} onReject={() => onRejectPending(block.id)} />}
                <div className="bg-canvas-base rounded-2xl border border-canvas-border p-6">
                    <div className="flex items-center gap-2 mb-4">
                        <Icon size={16} className="text-ink-400" />
                        <span className="text-[10px] uppercase tracking-[0.15em] font-semibold text-ink-400 font-sans">
                            {block.type === 'quiz_mc' ? 'Scelta multipla' : 'Risposta multipla'}
                        </span>
                    </div>
                    <input
                        type="text"
                        defaultValue={block.content}
                        className="w-full font-editorial text-[17px] text-ink-900 mb-4 bg-transparent outline-none"
                        placeholder="Domanda..."
                        onBlur={(e) => {
                            if (onUpdateBlock) onUpdateBlock(block.id, { question: e.target.value });
                        }}
                    />
                    <div className="flex flex-col gap-2">
                        {options.map((opt, i) => (
                            <div key={i} className="flex items-center gap-3 px-4 py-2.5 rounded-xl border border-canvas-border bg-white text-[14px] text-ink-600 font-sans">
                                <button
                                    onClick={() => {
                                        if (!onUpdateBlock) return;
                                        const newOpts = options.map((o, j) => block.type === 'quiz_mc'
                                            ? { ...o, correct: j === i }
                                            : j === i ? { ...o, correct: !o.correct } : o
                                        );
                                        onUpdateBlock(block.id, { options: newOpts });
                                    }}
                                    className={`w-5 h-5 rounded-full border shrink-0 flex items-center justify-center spring-transition ${
                                        opt.correct ? 'border-ink-900 bg-ink-900' : 'border-canvas-border hover:border-ink-400'
                                    }`}
                                >
                                    {opt.correct && <span className="w-2 h-2 rounded-full bg-white" />}
                                </button>
                                <input
                                    type="text"
                                    defaultValue={opt.text}
                                    className="flex-1 bg-transparent outline-none"
                                    placeholder={`Opzione ${i + 1}`}
                                    onBlur={(e) => {
                                        if (!onUpdateBlock) return;
                                        const newOpts = [...options];
                                        newOpts[i] = { ...newOpts[i], text: e.target.value };
                                        onUpdateBlock(block.id, { options: newOpts });
                                    }}
                                />
                            </div>
                        ))}
                    </div>
                </div>
            </div>
        );
    }

    if (block.type === 'quiz_tf') {
        const isCorrect = block.meta?.correct !== false;
        return (
            <div className={`my-10 group relative ${isPending ? 'ring-2 ring-amber-400/60 bg-amber-50/30 rounded-xl p-2' : ''}`}>
                {onBlockAction && <BlockHoverHandle blockId={block.id} onAction={onBlockAction} />}
                {isPending && onApprovePending && onRejectPending && <BlockApprovalOverlay onApprove={() => onApprovePending(block.id)} onReject={() => onRejectPending(block.id)} />}
                <div className="bg-canvas-base rounded-2xl border border-canvas-border p-6">
                    <div className="flex items-center gap-2 mb-4">
                        <ToggleLeft size={16} className="text-ink-400" />
                        <span className="text-[10px] uppercase tracking-[0.15em] font-semibold text-ink-400 font-sans">Vero o Falso</span>
                    </div>
                    <input
                        type="text"
                        defaultValue={block.content}
                        className="w-full font-editorial text-[17px] text-ink-900 mb-4 bg-transparent outline-none"
                        placeholder="Affermazione..."
                        onBlur={(e) => {
                            if (onUpdateBlock) onUpdateBlock(block.id, { statement: e.target.value });
                        }}
                    />
                    <div className="flex gap-3">
                        <button
                            onClick={() => { if (onUpdateBlock) onUpdateBlock(block.id, { correct: true }); }}
                            className={`flex-1 py-2.5 rounded-xl border text-[14px] font-medium font-sans spring-transition ${
                                isCorrect ? 'border-ink-900 bg-ink-900 text-white' : 'border-canvas-border text-ink-600 hover:border-ink-400'
                            }`}
                        >Vero</button>
                        <button
                            onClick={() => { if (onUpdateBlock) onUpdateBlock(block.id, { correct: false }); }}
                            className={`flex-1 py-2.5 rounded-xl border text-[14px] font-medium font-sans spring-transition ${
                                !isCorrect ? 'border-ink-900 bg-ink-900 text-white' : 'border-canvas-border text-ink-600 hover:border-ink-400'
                            }`}
                        >Falso</button>
                    </div>
                </div>
            </div>
        );
    }

    if (block.type === 'quiz_open') {
        return (
            <div className={`my-10 group relative ${isPending ? 'ring-2 ring-amber-400/60 bg-amber-50/30 rounded-xl p-2' : ''}`}>
                {onBlockAction && <BlockHoverHandle blockId={block.id} onAction={onBlockAction} />}
                {isPending && onApprovePending && onRejectPending && <BlockApprovalOverlay onApprove={() => onApprovePending(block.id)} onReject={() => onRejectPending(block.id)} />}
                <div className="bg-canvas-base rounded-2xl border border-canvas-border p-6">
                    <div className="flex items-center gap-2 mb-4">
                        <MessageSquare size={16} className="text-ink-400" />
                        <span className="text-[10px] uppercase tracking-[0.15em] font-semibold text-ink-400 font-sans">Domanda aperta</span>
                    </div>
                    <input
                        type="text"
                        defaultValue={block.content}
                        className="w-full font-editorial text-[17px] text-ink-900 mb-4 bg-transparent outline-none"
                        placeholder="Domanda..."
                        onBlur={(e) => {
                            if (onUpdateBlock) onUpdateBlock(block.id, { question: e.target.value });
                        }}
                    />
                    <textarea
                        defaultValue={(block.meta?.rubric as string) || ''}
                        placeholder="Rubrica di valutazione (opzionale)..."
                        className="w-full h-24 rounded-xl border border-canvas-border bg-white p-3 text-[13px] text-ink-600 font-sans outline-none resize-none"
                        onBlur={(e) => {
                            if (onUpdateBlock) onUpdateBlock(block.id, { rubric: e.target.value });
                        }}
                    />
                </div>
            </div>
        );
    }

    if (block.type === 'quiz_match') {
        const pairs = (block.meta?.pairs as { left: string; right: string }[]) || [];
        return (
            <div className={`my-10 group relative ${isPending ? 'ring-2 ring-amber-400/60 bg-amber-50/30 rounded-xl p-2' : ''}`}>
                {onBlockAction && <BlockHoverHandle blockId={block.id} onAction={onBlockAction} />}
                {isPending && onApprovePending && onRejectPending && <BlockApprovalOverlay onApprove={() => onApprovePending(block.id)} onReject={() => onRejectPending(block.id)} />}
                <div className="bg-canvas-base rounded-2xl border border-canvas-border p-6">
                    <div className="flex items-center gap-2 mb-4">
                        <Link2 size={16} className="text-ink-400" />
                        <span className="text-[10px] uppercase tracking-[0.15em] font-semibold text-ink-400 font-sans">Abbinamento</span>
                    </div>
                    <div className="grid grid-cols-2 gap-3">
                        {pairs.map((pair, i) => (
                            <div key={i} className="contents">
                                <input
                                    type="text"
                                    defaultValue={pair.left}
                                    className="px-4 py-2.5 rounded-xl border border-canvas-border bg-white text-[14px] text-ink-900 font-sans outline-none"
                                    onBlur={(e) => {
                                        if (!onUpdateBlock) return;
                                        const newPairs = [...pairs];
                                        newPairs[i] = { ...newPairs[i], left: e.target.value };
                                        onUpdateBlock(block.id, { pairs: newPairs });
                                    }}
                                />
                                <input
                                    type="text"
                                    defaultValue={pair.right}
                                    className="px-4 py-2.5 rounded-xl border border-dashed border-canvas-border text-[14px] text-ink-600 font-sans outline-none"
                                    onBlur={(e) => {
                                        if (!onUpdateBlock) return;
                                        const newPairs = [...pairs];
                                        newPairs[i] = { ...newPairs[i], right: e.target.value };
                                        onUpdateBlock(block.id, { pairs: newPairs });
                                    }}
                                />
                            </div>
                        ))}
                    </div>
                </div>
            </div>
        );
    }

    if (block.type === 'quiz_fill') {
        return (
            <div className={`my-10 group relative ${isPending ? 'ring-2 ring-amber-400/60 bg-amber-50/30 rounded-xl p-2' : ''}`}>
                {onBlockAction && <BlockHoverHandle blockId={block.id} onAction={onBlockAction} />}
                {isPending && onApprovePending && onRejectPending && <BlockApprovalOverlay onApprove={() => onApprovePending(block.id)} onReject={() => onRejectPending(block.id)} />}
                <div className="bg-canvas-base rounded-2xl border border-canvas-border p-6">
                    <div className="flex items-center gap-2 mb-4">
                        <PenLine size={16} className="text-ink-400" />
                        <span className="text-[10px] uppercase tracking-[0.15em] font-semibold text-ink-400 font-sans">Riempi gli spazi</span>
                    </div>
                    <input
                        type="text"
                        defaultValue={block.content}
                        className="w-full font-editorial text-[17px] text-ink-600 leading-relaxed bg-transparent outline-none"
                        placeholder="Inserisci la parola ___ nel testo."
                        onBlur={(e) => {
                            if (onUpdateBlock) onUpdateBlock(block.id, { text: e.target.value });
                        }}
                    />
                </div>
            </div>
        );
    }

    // paragraph (default)
    return (
        <div className={`mb-0 group relative ${isPending ? 'ring-2 ring-amber-400/60 bg-amber-50/30 rounded-xl p-2' : ''}`}>
            {onBlockAction && <BlockHoverHandle blockId={block.id} onAction={onBlockAction} />}
            {isPending && onApprovePending && onRejectPending && <BlockApprovalOverlay onApprove={() => onApprovePending(block.id)} onReject={() => onRejectPending(block.id)} />}
            <InlineBlockEditor
                blockId={block.id}
                html={block.content}
                editorClass="font-editorial text-[19px] leading-[1.65] text-ink-600"
                onBlurSave={onSaveBlockEdit}
                onAIRewrite={onAIRewriteSelection}
                isAILoading={isAIRewriting}
            />
        </div>
    );
}

export function LivePreview({
    contentHtml,
    contentJson,
    onSaveBlockEdit,
    onAISubmitSection,
    onSectionSelect,
    onAIRewriteSelection,
    onBlockAction,
    onAddBlock,
    onUpdateBlock,
    isAIRewriting,
    pendingBlockIds,
    onApprovePending,
    onRejectPending,
}: LivePreviewProps) {
    const [focusedSectionId, setFocusedSectionId] = useState<string | null>(null);
    const [aiLoadingSectionId, setAiLoadingSectionId] = useState<string | null>(null);

    const blocks = useMemo(() => {
        if (contentJson?.blocks?.length) return documentJsonToBlocks(contentJson);
        return parseHtmlToBlocks(contentHtml);
    }, [contentJson, contentHtml]);
    const sections = useMemo(() => parseHtmlToSections(contentHtml), [contentHtml]);

    const handleAIEditSection = useCallback((sectionId: string) => {
        setFocusedSectionId(sectionId);
    }, []);

    const handleAICancelSection = useCallback(() => {
        setFocusedSectionId(null);
    }, []);

    const handleAISubmit = useCallback((sectionId: string, instructions: string) => {
        setAiLoadingSectionId(sectionId);
        onAISubmitSection(sectionId, instructions);
        setTimeout(() => {
            setAiLoadingSectionId(null);
            setFocusedSectionId(null);
        }, 1000);
    }, [onAISubmitSection]);

    const handleHeadingClick = useCallback((sectionId: string, sectionTitle: string) => {
        onSectionSelect?.(sectionId, sectionTitle);
    }, [onSectionSelect]);

    if (blocks.length === 0) {
        return (
            <div className="flex h-full items-center justify-center">
                <div className="text-ink-400 text-lg">Nessun contenuto da visualizzare.</div>
            </div>
        );
    }

    const sectionBlockMap = buildSectionBlockMap(blocks, sections);

    return (
        <div className="w-full max-w-[640px] mx-auto py-12 pb-32 pl-12">
            {sections.map((section, sectionIndex) => {
                const sectionBlocks = sectionBlockMap.get(section.id) ?? [];
                const isFocused = focusedSectionId === section.id;
                const isDimmed = focusedSectionId !== null && focusedSectionId !== section.id;
                const isAILoading = aiLoadingSectionId === section.id;

                return (
                    <SectionGroup
                        key={section.id}
                        title={section.title}
                        isFocused={isFocused}
                        isDimmed={isDimmed}
                        onAIEdit={() => handleAIEditSection(section.id)}
                        isAILoading={isAILoading}
                        showAIEditButton={false}
                    >
                        {isFocused && !isAILoading && (
                            <SectionAIInput
                                sectionTitle={section.title}
                                onSubmit={(instructions) => handleAISubmit(section.id, instructions)}
                                onCancel={handleAICancelSection}
                                isLoading={false}
                            />
                        )}

                        {sectionBlocks.map((block, blockIndex) => (
                            <Fragment key={block.id}>
                                {renderBlock(block, sectionIndex, section, onSaveBlockEdit, onBlockAction, onAIRewriteSelection, handleHeadingClick, onUpdateBlock, isAIRewriting, pendingBlockIds, onApprovePending, onRejectPending)}

                                {/* Insert line between blocks */}
                                {onAddBlock && blockIndex < sectionBlocks.length - 1 && (
                                    <BlockInsertLine
                                        onInsert={(type) => onAddBlock(type, block.id)}
                                    />
                                )}
                            </Fragment>
                        ))}

                        {/* Insert line at end of section */}
                        {onAddBlock && sectionBlocks.length > 0 && (
                            <BlockInsertLine
                                onInsert={(type) => onAddBlock(type, sectionBlocks[sectionBlocks.length - 1].id)}
                            />
                        )}
                    </SectionGroup>
                );
            })}
        </div>
    );
}
