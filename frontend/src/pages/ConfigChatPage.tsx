import { useState, useEffect, useRef, useCallback } from 'react';
import { useParams, useSearchParams, useNavigate } from 'react-router-dom';
import { apiClient } from '../api/client.ts';
import { getApiBaseUrl } from '../api/base.ts';
import { getLocalPublicRuntimeBootstrap } from '../api/dev.ts';
import { useAuthStore } from '../store/authStore.ts';
import { isLocalPublicRuntimeEnabled } from '../runtime/publicRuntime.ts';
import { MarkdownContent } from '../components/ui/MarkdownContent.tsx';
import {
  Send,
  Check,
  Loader2,
  ArrowLeft,
  Eye,
  Play,
  Download,
  ChevronDown,
  ChevronRight,
  BookOpen,
} from 'lucide-react';
import { SuggestedAnswers } from '../components/chat/SuggestedAnswers.tsx';
import type { ModuleResponse } from '../api/materials.ts';

const API_BASE_URL = getApiBaseUrl();

/** Strip :::OPTIONS:::...:::END_OPTIONS::: and <thinking>...</thinking> (including partial/unclosed) from text. */
function stripHiddenTags(text: string): string {
  // Remove complete :::OPTIONS::: blocks
  let clean = text.replace(/:::OPTIONS:::[\s\S]*?:::END_OPTIONS:::/g, '');
  // Remove partial/unclosed :::OPTIONS::: (streaming — tag started but not closed yet)
  clean = clean.replace(/:::OPTIONS:::[\s\S]*$/g, '');
  // Remove complete <thinking> blocks
  clean = clean.replace(/<thinking>[\s\S]*?<\/thinking>/g, '');
  // Remove partial/unclosed <thinking>
  clean = clean.replace(/<thinking>[\s\S]*$/g, '');
  return clean.trim();
}

interface ChatMessage {
  id: string;
  role: 'user' | 'assistant' | 'system';
  content: string;
  message_type?: string;
  metadata?: Record<string, unknown>;
  options?: string[];
}

interface ConfigState {
  material_type: string | null;
  collected: Record<string, unknown>;
  pending_questions: string[];
  current_config: Record<string, unknown>;
}

type Phase =
  | 'chat'           // Chatting with AI to configure
  | 'config_ready'   // Config ready, waiting for approval
  | 'approved'       // Config approved, building structure
  | 'structure'      // Structure ready, waiting for approval
  | 'generating'     // Content being generated
  | 'ready'          // Material ready
  | 'error';         // Something went wrong

const FORMAT_LABELS: Record<string, string> = {
  course: 'Corso Completo',
  quiz: 'Schede di Verifica',
  slides: 'Slide/Presentazione',
  flashcards: 'Set di Flashcard',
  checklist: 'Checklist Operativa',
  map: 'Mappa Concettuale',
};

export function ConfigChatPage() {
  const { id: projectId, sessionId } = useParams<{ id: string; sessionId: string }>();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const token = useAuthStore((s) => s.accessToken);

  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState('');
  const [isStreaming, setIsStreaming] = useState(false);
  const [phase, setPhase] = useState<Phase>('chat');
  const [configState, setConfigState] = useState<ConfigState | null>(null);
  const [materialId, setMaterialId] = useState<string | null>(null);
  const [structure, setStructure] = useState<Record<string, unknown>[] | null>(null);
  const [generationProgress, setGenerationProgress] = useState<string>('');
  const [error, setError] = useState<string | null>(null);
  const [exportFormat, setExportFormat] = useState('pdf');
  const [isExporting, setIsExporting] = useState(false);
  const [exportResult, setExportResult] = useState<{ export_id: string; download_url?: string } | null>(null);
  const [previewModules, setPreviewModules] = useState<ModuleResponse[]>([]);
  const [expandedModule, setExpandedModule] = useState<number | null>(null);

  const messagesEndRef = useRef<HTMLDivElement>(null);
  const chatContainerRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const sentInitialMessage = useRef(false);

  const scrollToBottom = useCallback(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, []);

  useEffect(() => {
    if ((projectId && sessionId) || !isLocalPublicRuntimeEnabled()) return;

    let cancelled = false;

    async function bootstrapChatContext() {
      try {
        const bootstrap = await getLocalPublicRuntimeBootstrap();
        const bootstrapProjectId = bootstrap?.project?.id;
        const bootstrapSessionId = bootstrap?.configuration_session?.id;

        if (!cancelled && bootstrapProjectId && bootstrapSessionId) {
          navigate(`/project/${bootstrapProjectId}/chat/${bootstrapSessionId}`, {
            replace: true,
          });
        }
      } catch (err) {
        console.error('ConfigChatPage local public runtime bootstrap error:', err);
        if (!cancelled) {
          setError('Failed to resolve local public runtime context');
          setPhase('error');
        }
      }
    }

    void bootstrapChatContext();

    return () => {
      cancelled = true;
    };
  }, [projectId, sessionId, navigate]);

  // Load existing messages and config state
  useEffect(() => {
    if (!sessionId) return;

    Promise.all([
      apiClient.get(`/chat/sessions/${sessionId}/messages`),
      apiClient.get(`/chat/sessions/${sessionId}/config`),
      apiClient.get(`/chat/sessions/${sessionId}`),
    ]).then(([msgsRes, configRes, sessionRes]) => {
      // Strip hidden tags from messages loaded from DB (old messages may contain raw tags)
      const cleaned = (msgsRes.data as ChatMessage[]).map((m) =>
        m.role === 'assistant' ? { ...m, content: stripHiddenTags(m.content) } : m,
      );
      setMessages(cleaned);
      setConfigState(configRes.data);

      const session = sessionRes.data;
      if (session.material_id) {
        setMaterialId(session.material_id);
        // Check material status
        apiClient.get(`/materials/${session.material_id}`).then((matRes) => {
          const status = matRes.data.status;
          if (status === 'ready') setPhase('ready');
          else if (status === 'generating') {
            setPhase('generating');
            pollMaterialStatus(session.material_id);
          } else if (status === 'awaiting_approval') {
            setPhase('structure');
            loadStructure(session.material_id);
          } else if (status === 'error') {
            setPhase('error');
            setError(matRes.data.error_message || 'Generation failed');
          }
        });
      } else if (session.config_status === 'ready') {
        setPhase('config_ready');
      }
    }).catch(console.error);
  }, [sessionId]);

  // Auto-send initial message if format is specified
  useEffect(() => {
    if (sentInitialMessage.current) return;
    const format = searchParams.get('format');
    if (format && messages.length === 0 && !isStreaming) {
      sentInitialMessage.current = true;
      const label = FORMAT_LABELS[format] || format;
      const initialMsg = `Vorrei creare: ${label}`;
      // Small delay to ensure session is ready
      setTimeout(() => sendMessage(initialMsg), 500);
    }
  }, [searchParams, messages.length, isStreaming]);

  // Fetch modules when material is ready
  useEffect(() => {
    if (phase === 'ready' && materialId && previewModules.length === 0) {
      apiClient
        .get(`/materials/${materialId}/modules`)
        .then((res) => setPreviewModules(res.data))
        .catch(console.error);
    }
  }, [phase, materialId]);

  useEffect(() => {
    scrollToBottom();
  }, [messages, scrollToBottom]);

  const getInputValue = () => {
    // Read from ref first (handles browser automation), fallback to state
    return inputRef.current?.value || input;
  };

  const sendMessage = async (content?: string) => {
    const text = (content || getInputValue()).trim();
    if (!sessionId || !text || isStreaming) return;

    const userMsg: ChatMessage = {
      id: `temp-${Date.now()}`,
      role: 'user',
      content: text,
    };
    setMessages((prev) => [...prev, userMsg]);
    setInput('');
    if (inputRef.current) inputRef.current.value = '';
    setIsStreaming(true);
    setError(null);

    try {
      const response = await fetch(
        `${API_BASE_URL}/api/v1/chat/sessions/${sessionId}/messages`,
        {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            Authorization: `Bearer ${token}`,
          },
          body: JSON.stringify({ content: text }),
        },
      );

      if (!response.ok) {
        throw new Error(`Chat failed: ${response.status}`);
      }

      const reader = response.body?.getReader();
      if (!reader) throw new Error('No stream');

      const decoder = new TextDecoder();
      let buffer = '';
      let assistantContent = '';
      const assistantId = `assistant-${Date.now()}`;

      // Add empty assistant message
      setMessages((prev) => [
        ...prev,
        { id: assistantId, role: 'assistant', content: '' },
      ]);

      const processLine = async (line: string) => {
        if (!line.startsWith('data: ')) return;
        const raw = line.slice(6).trim();
        if (!raw) return;

        try {
          const data = JSON.parse(raw);

          if (data.token) {
            assistantContent += data.token;
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId ? { ...m, content: stripHiddenTags(assistantContent) } : m,
              ),
            );
          }

          if (data.done) {
            const opts = Array.isArray(data.metadata?.options)
              ? (data.metadata.options as string[])
              : undefined;
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId
                  ? {
                      ...m,
                      content: stripHiddenTags(assistantContent),
                      message_type: data.message_type,
                      metadata: data.metadata,
                      options: opts,
                    }
                  : m,
              ),
            );

            if (data.metadata?.proposed_config) {
              const configRes = await apiClient.get(
                `/chat/sessions/${sessionId}/config`,
              );
              setConfigState(configRes.data);
              const sessionRes = await apiClient.get(
                `/chat/sessions/${sessionId}`,
              );
              if (sessionRes.data.config_status === 'ready') {
                setPhase('config_ready');
              }
            }
          }
        } catch {
          // Ignore parse errors
        }
      };

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop() ?? '';

        for (const line of lines) {
          await processLine(line);
        }
      }

      // Flush any remaining data in buffer (e.g. done frame without trailing newline)
      if (buffer.trim()) {
        await processLine(buffer);
      }
    } catch (err) {
      console.error('Stream error:', err);
      setError(String(err));
    } finally {
      setIsStreaming(false);
    }
  };

  const approveConfig = async () => {
    if (!sessionId) return;
    setPhase('approved');
    try {
      const res = await apiClient.post(`/chat/sessions/${sessionId}/config/approve`);
      const mid = res.data.material_id;
      setMaterialId(mid);

      // Build structure
      setMessages((prev) => [
        ...prev,
        {
          id: `sys-${Date.now()}`,
          role: 'system',
          content: 'Configurazione approvata. Costruzione struttura in corso...',
        },
      ]);

      await loadStructure(mid);
    } catch (err) {
      console.error('Approve error:', err);
      setPhase('error');
      setError('Failed to approve config');
    }
  };

  const loadStructure = async (mid: string) => {
    try {
      const res = await apiClient.get(`/materials/${mid}/structure`);
      setStructure(res.data.modules || []);
      setPhase('structure');
    } catch (err) {
      console.error('Structure error:', err);
      setPhase('error');
      setError('Failed to load structure');
    }
  };

  const approveStructure = async () => {
    if (!materialId) return;
    setPhase('generating');
    try {
      await apiClient.post(`/materials/${materialId}/structure/approve`);
      setMessages((prev) => [
        ...prev,
        {
          id: `sys-${Date.now()}`,
          role: 'system',
          content: 'Struttura approvata. Generazione contenuti in corso...',
        },
      ]);
      pollMaterialStatus(materialId);
    } catch (err) {
      console.error('Structure approve error:', err);
      setPhase('error');
      setError('Failed to approve structure');
    }
  };

  const pollMaterialStatus = (mid: string) => {
    const interval = setInterval(async () => {
      try {
        const res = await apiClient.get(`/materials/${mid}`);
        const status = res.data.status;
        setGenerationProgress(
          `Stato: ${status} - Moduli: ${res.data.module_count || 0}`,
        );

        if (status === 'ready') {
          clearInterval(interval);
          setPhase('ready');
          setMessages((prev) => [
            ...prev,
            {
              id: `sys-${Date.now()}`,
              role: 'system',
              content: 'Generazione completata! Il materiale è pronto.',
            },
          ]);
        } else if (status === 'error') {
          clearInterval(interval);
          setPhase('error');
          setError(res.data.error_message || 'Generation failed');
        }
      } catch {
        // Keep polling
      }
    }, 5000);

    // Cleanup after 30 minutes max
    setTimeout(() => clearInterval(interval), 30 * 60 * 1000);
  };

  const handleExport = async () => {
    if (!materialId || isExporting) return;
    setIsExporting(true);
    setExportResult(null);
    try {
      const res = await apiClient.post(`/materials/${materialId}/export`, {
        format: exportFormat,
      });
      setExportResult(res.data);
    } catch (err) {
      console.error('Export error:', err);
      setError('Export failed');
    } finally {
      setIsExporting(false);
    }
  };

  const renderMessage = (msg: ChatMessage, index: number) => {
    if (msg.role === 'system') {
      return (
        <div key={msg.id} className="flex justify-center my-4">
          <div className="bg-blue-50 text-blue-700 px-4 py-2 rounded-full text-[13px] font-medium">
            {msg.content}
          </div>
        </div>
      );
    }

    const isUser = msg.role === 'user';
    // Always strip hidden tags at render time (safety net)
    const displayContent = isUser ? msg.content : stripHiddenTags(msg.content);
    // Only show options on the very last message (not on older messages)
    const isLast = index === messages.length - 1;
    const hasOpts = isLast && !!msg.options && msg.options.length > 0;
    return (
      <div key={msg.id}>
        <div className={`flex ${isUser ? 'justify-end' : 'justify-start'} mb-2`}>
          <div
            className={`max-w-[75%] px-4 py-3 rounded-2xl text-[14px] leading-relaxed ${
              isUser
                ? 'bg-ink-900 text-white rounded-br-md'
                : hasOpts
                  ? 'bg-canvas-panel border border-canvas-border text-ink-900 rounded-bl-md font-medium'
                  : 'bg-canvas-panel border border-canvas-border text-ink-900 rounded-bl-md'
            }`}
          >
            <MarkdownContent content={displayContent} />
          </div>
        </div>
        {hasOpts && (
          <div className="mb-4 ml-1">
            <SuggestedAnswers
              options={msg.options!}
              onSelect={(opt) => void sendMessage(opt)}
              disabled={isStreaming}
            />
          </div>
        )}
      </div>
    );
  };

  return (
    <div className="flex flex-col h-full">
      {/* Header */}
      <header className="border-b border-canvas-border px-6 py-4 flex items-center gap-4 shrink-0">
        <button
          onClick={() => navigate('/')}
          className="text-ink-400 hover:text-ink-900 spring-transition"
        >
          <ArrowLeft size={18} />
        </button>
        <div>
          <h1 className="text-[15px] font-medium text-ink-900">
            Configurazione Materiale
          </h1>
          <p className="text-[12px] text-ink-400 mt-0.5">
            {configState?.material_type
              ? FORMAT_LABELS[configState.material_type] || configState.material_type
              : 'Descrivi cosa vuoi creare'}
          </p>
        </div>
        {phase !== 'chat' && (
          <div className="ml-auto flex items-center gap-2">
            <span
              className={`px-3 py-1 rounded-full text-[11px] font-bold uppercase tracking-wider ${
                phase === 'ready'
                  ? 'bg-green-100 text-green-700'
                  : phase === 'error'
                    ? 'bg-red-100 text-red-700'
                    : phase === 'generating'
                      ? 'bg-yellow-100 text-yellow-700'
                      : 'bg-blue-100 text-blue-700'
              }`}
            >
              {phase === 'config_ready' && 'Config Pronta'}
              {phase === 'approved' && 'Approvata'}
              {phase === 'structure' && 'Struttura Pronta'}
              {phase === 'generating' && 'Generazione...'}
              {phase === 'ready' && 'Pronto'}
              {phase === 'error' && 'Errore'}
            </span>
          </div>
        )}
      </header>

      {/* Messages */}
      <div
        ref={chatContainerRef}
        className="flex-1 overflow-y-auto px-6 py-6"
      >
        {messages.length === 0 && !isStreaming && (
          <div className="flex flex-col items-center justify-center h-full text-center">
            <p className="text-ink-400 text-[15px] font-medium mb-2">
              Descrivi il materiale che vuoi creare
            </p>
            <p className="text-ink-400 text-[13px] max-w-md">
              L'AI ti guiderà nella configurazione, raccogliendo tutte le
              informazioni necessarie per generare il contenuto.
            </p>
          </div>
        )}

        {messages.map((msg, idx) => renderMessage(msg, idx))}

        {isStreaming && (
          <div className="flex items-center gap-2 text-ink-400 text-[13px] ml-2">
            <Loader2 size={14} className="animate-spin" />
            <span>Sta scrivendo...</span>
          </div>
        )}

        <div ref={messagesEndRef} />
      </div>

      {/* Config Ready Panel */}
      {phase === 'config_ready' && configState?.current_config && (
        <div className="border-t border-canvas-border bg-canvas-panel px-6 py-4">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-[13px] font-bold text-ink-900">
              Configurazione Pronta
            </h3>
            <button
              onClick={approveConfig}
              className="flex items-center gap-2 bg-green-600 text-white px-4 py-2 rounded-lg text-[13px] font-medium hover:bg-green-700 spring-transition"
            >
              <Check size={14} /> Approva e Genera
            </button>
          </div>
          <div className="grid grid-cols-2 gap-2">
            {Object.entries(configState.current_config).map(([key, value]) => (
              <div key={key} className="text-[12px]">
                <span className="text-ink-400 font-medium">{key}:</span>{' '}
                <span className="text-ink-900">
                  {typeof value === 'object' ? JSON.stringify(value) : String(value)}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Structure Panel */}
      {phase === 'structure' && structure && (
        <div className="border-t border-canvas-border bg-canvas-panel px-6 py-4 max-h-60 overflow-y-auto">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-[13px] font-bold text-ink-900">
              Struttura Proposta ({structure.length} moduli)
            </h3>
            <button
              onClick={approveStructure}
              className="flex items-center gap-2 bg-green-600 text-white px-4 py-2 rounded-lg text-[13px] font-medium hover:bg-green-700 spring-transition"
            >
              <Play size={14} /> Approva e Avvia Generazione
            </button>
          </div>
          <div className="space-y-2">
            {structure.map((mod, i) => (
              <div
                key={i}
                className="flex items-center gap-3 p-2 bg-canvas-base rounded-lg"
              >
                <span className="text-[11px] font-bold text-ink-400 w-6 text-center">
                  {i + 1}
                </span>
                <span className="text-[13px] text-ink-900 font-medium">
                  {(mod as Record<string, unknown>).title as string}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Generation Progress */}
      {phase === 'generating' && (
        <div className="border-t border-canvas-border bg-yellow-50 px-6 py-4">
          <div className="flex items-center gap-3">
            <Loader2 size={16} className="animate-spin text-yellow-700" />
            <div>
              <p className="text-[13px] font-medium text-yellow-700">
                Generazione in corso...
              </p>
              {generationProgress && (
                <p className="text-[12px] text-yellow-600 mt-0.5">
                  {generationProgress}
                </p>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Ready Panel — Module Preview + Export */}
      {phase === 'ready' && materialId && (
        <div className="border-t border-canvas-border bg-canvas-panel flex flex-col max-h-[60vh] overflow-hidden">
          {/* Header bar */}
          <div className="flex items-center justify-between px-6 py-3 bg-green-50 shrink-0">
            <div className="flex items-center gap-3">
              <Check size={16} className="text-green-700" />
              <p className="text-[13px] font-medium text-green-700">
                Materiale pronto — {previewModules.length} moduli
              </p>
            </div>
            <div className="flex items-center gap-3">
              {/* Export */}
              <div className="flex items-center gap-1">
                <select
                  value={exportFormat}
                  onChange={(e) => setExportFormat(e.target.value)}
                  className="text-[12px] border border-canvas-border rounded-lg px-2 py-1.5 bg-white"
                >
                  <option value="pdf">PDF</option>
                  <option value="pptx">PPTX</option>
                  <option value="docx">DOCX</option>
                  <option value="html5">HTML5</option>
                  <option value="scorm12">SCORM 1.2</option>
                  <option value="scorm2004">SCORM 2004</option>
                </select>
                <button
                  onClick={handleExport}
                  disabled={isExporting}
                  className="flex items-center gap-1.5 bg-ink-900 text-white px-3 py-1.5 rounded-lg text-[12px] font-medium hover:opacity-90 spring-transition disabled:opacity-50"
                >
                  {isExporting ? (
                    <Loader2 size={12} className="animate-spin" />
                  ) : (
                    <Download size={12} />
                  )}
                  Esporta
                </button>
              </div>

              {exportResult?.download_url && (
                <a
                  href={exportResult.download_url}
                  download
                  rel="noopener noreferrer"
                  className="flex items-center gap-1.5 bg-green-600 text-white px-3 py-1.5 rounded-lg text-[12px] font-medium hover:bg-green-700"
                >
                  <Download size={12} /> Scarica
                </a>
              )}

              {/* Open in Course Studio */}
              <button
                onClick={() =>
                  navigate(
                    `/project/${projectId}/material/${materialId}`,
                  )
                }
                className="flex items-center gap-1.5 bg-blue-600 text-white px-3 py-1.5 rounded-lg text-[12px] font-medium hover:bg-blue-700 spring-transition"
              >
                <Eye size={12} /> Modifica nel Course Studio
              </button>
            </div>
          </div>

          {/* Module list — scrollable */}
          {previewModules.length > 0 && (
            <div className="overflow-y-auto px-6 py-3">
              <div className="space-y-1">
                {previewModules.map((mod) => (
                  <div key={mod.id} className="border border-canvas-border rounded-lg overflow-hidden">
                    <button
                      onClick={() =>
                        setExpandedModule(
                          expandedModule === mod.order_index ? null : mod.order_index,
                        )
                      }
                      className="w-full flex items-center gap-3 px-4 py-3 hover:bg-canvas-base spring-transition text-left"
                    >
                      {expandedModule === mod.order_index ? (
                        <ChevronDown size={14} className="text-ink-400 shrink-0" />
                      ) : (
                        <ChevronRight size={14} className="text-ink-400 shrink-0" />
                      )}
                      <BookOpen size={14} className="text-ink-400 shrink-0" />
                      <span className="text-[13px] font-medium text-ink-900 flex-1">
                        {mod.order_index + 1}. {mod.title}
                      </span>
                      {mod.duration_minutes && (
                        <span className="text-[11px] text-ink-400">
                          {mod.duration_minutes} min
                        </span>
                      )}
                    </button>
                    {expandedModule === mod.order_index && mod.content_md && (
                      <div className="px-4 pb-4 border-t border-canvas-border bg-canvas-base">
                        <div className="mt-3 text-[13px] leading-relaxed max-h-80 overflow-y-auto">
                          <MarkdownContent content={mod.content_md} />
                        </div>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Error Panel */}
      {phase === 'error' && error && (
        <div className="border-t border-canvas-border bg-red-50 px-6 py-4">
          <p className="text-[13px] text-red-700 font-medium">{error}</p>
        </div>
      )}

      {/* Input */}
      {(phase === 'chat' || phase === 'config_ready') && (
        <div className="border-t border-canvas-border px-6 py-4">
          <div className="flex items-end gap-3 max-w-3xl mx-auto">
            <textarea
              ref={inputRef}
              rows={1}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onInput={(e) => setInput((e.target as HTMLTextAreaElement).value)}
              placeholder="Scrivi un messaggio..."
              className="flex-1 resize-none outline-none text-[14px] text-ink-900 placeholder-ink-400 bg-canvas-panel border border-canvas-border rounded-xl px-4 py-3 focus:border-ink-300 spring-transition"
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault();
                  void sendMessage();
                }
              }}
            />
            <button
              onClick={() => void sendMessage()}
              disabled={isStreaming}
              className="w-10 h-10 flex items-center justify-center rounded-xl bg-ink-900 text-white hover:opacity-90 spring-transition disabled:opacity-40 shrink-0"
            >
              {isStreaming ? (
                <Loader2 size={16} className="animate-spin" />
              ) : (
                <Send size={16} />
              )}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
