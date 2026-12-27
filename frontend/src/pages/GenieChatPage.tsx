import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  ChevronDown,
  Clock,
  Compass,
  Loader2,
  MessageSquarePlus,
  Mic,
  MicOff,
  Send,
  ShieldCheck,
  ShoppingBag,
  Sparkles,
  Square,
  Trash2,
  Wallet,
  X,
} from 'lucide-react';
import { BrandMark } from '../components/BrandMark';
import { CartPanel } from '../components/CartPanel';
import { RecommendationCard } from '../components/RecommendationCard';
import { SafeMarkdown } from '../components/SafeMarkdown';
import { SafetyPassport } from '../components/SafetyPassport';
import { ToolTracePanel } from '../components/ToolTracePanel';
import { TradeOffCard } from '../components/TradeOffCard';
import { useAuth } from '../context/AuthContext';
import { useCart } from '../context/CartContext';
import { api, buildApiUrl } from '../lib/api';
import { streamSseRequest } from '../lib/sse';
import { useSpeechRecognition, type SpeechLanguage } from '../lib/useSpeechRecognition';
import type {
  ConversationState,
  GenieConversationSummary,
  GenieMessageResponse,
  OrderConfirmationResponse,
  PendingConsent,
  RankedDishRecommendation,
  SafetyPassport as SafetyPassportData,
  ToolTraceEvent,
  TradeOffProposal,
  UsageMetrics,
} from '../types/api';

interface LiveTurn {
  text: string;
  traces: ToolTraceEvent[];
  recommendations: RankedDishRecommendation[];
  passport: SafetyPassportData | null;
  tradeOffs: TradeOffProposal[];
  preview: OrderConfirmationResponse | null;
  pendingConsent: PendingConsent | null;
  metrics: UsageMetrics | null;
  clarification: string | null;
}

const emptyLiveTurn = (): LiveTurn => ({
  text: '',
  traces: [],
  recommendations: [],
  passport: null,
  tradeOffs: [],
  preview: null,
  pendingConsent: null,
  metrics: null,
  clarification: null,
});

export const GenieChatPage: React.FC = () => {
  const { token, profile, logout } = useAuth();
  const { cart, refreshCart, updateQty, removeItem, clearAll } = useCart();
  const navigate = useNavigate();

  const [conversations, setConversations] = useState<GenieConversationSummary[]>([]);
  const [activeConvId, setActiveConvId] = useState<string | null>(null);
  const [messages, setMessages] = useState<GenieMessageResponse[]>([]);
  const [convState, setConvState] = useState<ConversationState | null>(null);
  const [input, setInput] = useState('');
  const [streaming, setStreaming] = useState(false);
  const [liveTurn, setLiveTurn] = useState<LiveTurn | null>(null);
  const [activePassport, setActivePassport] = useState<SafetyPassportData | null>(null);
  const [activePreview, setActivePreview] = useState<OrderConfirmationResponse | null>(null);
  const [actionBusy, setActionBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [mobilePanelOpen, setMobilePanelOpen] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);

  const activeConvIdRef = useRef<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const speechBaseRef = useRef<string>('');

  const voice = useSpeechRecognition({
    onTranscript: (transcript) => {
      // Insert recognized speech into the editable input only — never auto-submit or confirm orders.
      const base = speechBaseRef.current.trim();
      setInput(base ? `${base} ${transcript}` : transcript);
    },
  });

  const handleToggleVoice = () => {
    if (streaming) return;
    if (!voice.listening) {
      speechBaseRef.current = input;
    }
    voice.toggle();
  };

  useEffect(() => {
    activeConvIdRef.current = activeConvId;
  }, [activeConvId]);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' });
  }, [messages, liveTurn]);

  const loadConversations = useCallback(async () => {
    if (!token) return;
    try {
      const list = await api.listConversations(token);
      setConversations(list);
      if (!activeConvIdRef.current && list.length > 0) {
        setActiveConvId(list[0].id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load conversations.');
    }
  }, [token]);

  const loadConversationDetail = useCallback(
    async (convId: string) => {
      if (!token) return;
      try {
        const detail = await api.getConversation(token, convId);
        if (activeConvIdRef.current !== convId) return;
        setMessages(detail.messages);
        setConvState(detail.state);
        setActivePreview(null);
        const lastWithPassport = [...detail.messages]
          .reverse()
          .find((m) => m.metadata?.safety_passport);
        setActivePassport(lastWithPassport?.metadata?.safety_passport ?? null);
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Could not load conversation.');
      }
    },
    [token],
  );

  useEffect(() => {
    void loadConversations();
  }, [loadConversations]);

  useEffect(() => {
    // Cancel any in-flight stream when switching conversations so old events never leak.
    abortRef.current?.abort();
    abortRef.current = null;
    setStreaming(false);
    setLiveTurn(null);
    if (activeConvId) {
      void loadConversationDetail(activeConvId);
    } else {
      setMessages([]);
      setConvState(null);
      setActivePassport(null);
      setActivePreview(null);
    }
    return () => {
      abortRef.current?.abort();
    };
  }, [activeConvId, loadConversationDetail]);

  const createNewConversation = async () => {
    if (!token) return null;
    setError(null);
    const created = await api.createConversation(token);
    setConversations((prev) => [
      {
        id: created.id,
        title: created.title,
        pending_confirmation_id: created.pending_confirmation_id,
        created_at: created.created_at,
        updated_at: created.updated_at,
      },
      ...prev,
    ]);
    setActiveConvId(created.id);
    return created.id;
  };

  const handleDeleteConversation = async (convId: string) => {
    if (!token || !window.confirm('Delete this conversation?')) return;
    try {
      await api.deleteConversation(token, convId);
      setConversations((prev) => prev.filter((c) => c.id !== convId));
      if (activeConvId === convId) {
        setActiveConvId(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete conversation.');
    }
  };

  const sendMessageText = async (rawText: string) => {
    const text = rawText.trim();
    if (!token || !text || streaming) return;
    setError(null);

    let convId = activeConvId;
    if (!convId) {
      try {
        convId = await createNewConversation();
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Could not create conversation.');
        return;
      }
    }
    if (!convId) return;

    const targetConvId = convId;
    const optimisticUser: GenieMessageResponse = {
      id: `local-${Date.now()}`,
      conversation_id: targetConvId,
      role: 'user',
      content: text,
      metadata: {},
      created_at: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, optimisticUser]);
    setInput('');
    setStreaming(true);
    setLiveTurn(emptyLiveTurn());

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      await streamSseRequest(buildApiUrl(`/api/genie/conversations/${targetConvId}/stream`), {
        method: 'POST',
        token,
        body: { message: text },
        signal: controller.signal,
        onUnauthorized: logout,
        onEvent: (eventName, payload) => {
          // Strict guard: never let events from a stale conversation update current UI.
          if (activeConvIdRef.current !== targetConvId) return;
          const data = (payload ?? {}) as Record<string, unknown>;

          setLiveTurn((prev) => {
            const next = prev ? { ...prev, traces: [...prev.traces] } : emptyLiveTurn();
            switch (eventName) {
              case 'assistant_delta':
                next.text += String(data.text ?? '');
                break;
              case 'tool_call_started':
              case 'tool_call_completed': {
                const trace = data as unknown as ToolTraceEvent;
                const idx = next.traces.findIndex((t) => t.call_id === trace.call_id);
                if (idx >= 0) next.traces[idx] = trace;
                else next.traces.push(trace);
                break;
              }
              case 'recommendations':
                next.recommendations = (data.items as RankedDishRecommendation[]) ?? [];
                break;
              case 'safety_passport':
                next.passport = data as unknown as SafetyPassportData;
                setActivePassport(next.passport);
                break;
              case 'trade_off_proposal':
                next.tradeOffs = (data.proposals as TradeOffProposal[]) ?? [];
                break;
              case 'order_preview':
                next.preview = data as unknown as OrderConfirmationResponse;
                setActivePreview(next.preview);
                break;
              case 'confirmation_required':
                next.pendingConsent = data as unknown as PendingConsent;
                break;
              case 'clarification_required':
                next.clarification = String(data.question ?? '');
                break;
              case 'usage_metrics':
                next.metrics = data as unknown as UsageMetrics;
                break;
              case 'error':
                setError(String(data.message ?? 'Genie encountered an error.'));
                break;
              default:
                break;
            }
            return next;
          });
        },
      });
    } catch (err) {
      if (!(err instanceof DOMException && err.name === 'AbortError')) {
        setError(
          err instanceof Error
            ? `${err.message} Refreshing authoritative conversation and cart state.`
            : 'Stream interrupted.',
        );
      }
    } finally {
      if (activeConvIdRef.current === targetConvId) {
        setStreaming(false);
        setLiveTurn(null);
        await Promise.all([loadConversationDetail(targetConvId), refreshCart(), loadConversations()]);
      }
      if (abortRef.current === controller) {
        abortRef.current = null;
      }
    }
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (voice.listening) voice.stop();
    void sendMessageText(input);
  };

  const handleAcceptTradeOff = async (index: number) => {
    if (!token || !activeConvId || actionBusy) return;
    setActionBusy(true);
    setError(null);
    try {
      await api.acceptTradeOff(token, activeConvId, index);
      await loadConversationDetail(activeConvId);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not accept trade-off.');
    } finally {
      setActionBusy(false);
    }
  };

  const handleCartPreview = async () => {
    if (!activeConvId) {
      await sendMessageText('Preview my order');
      return;
    }
    // Route preview through Genie conversation so active hard constraints & consent binding remain intact.
    await sendMessageText('Preview my order');
  };

  const handleApproveHighValue = async (
    confirmationId: string,
    approveHv: boolean,
    ackBudget: boolean,
  ) => {
    if (!token || !activeConvId || actionBusy) return;
    setActionBusy(true);
    setError(null);
    try {
      await api.approveConversationConfirmation(token, activeConvId, {
        confirmation_id: confirmationId,
        approve_high_value: approveHv,
        acknowledge_budget_overrun: ackBudget,
      });
      await loadConversationDetail(activeConvId);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Approval failed.');
    } finally {
      setActionBusy(false);
    }
  };

  const handleConfirmOrder = async (confirmationId: string) => {
    if (!token || !activeConvId || actionBusy) return;
    setActionBusy(true);
    setError(null);
    try {
      const res = await api.confirmConversationOrder(token, activeConvId, confirmationId);
      setActivePreview(null);
      await Promise.all([loadConversationDetail(activeConvId), refreshCart()]);
      navigate(`/orders?highlight=${encodeURIComponent(res.order.id)}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Order confirmation failed.');
      await Promise.all([loadConversationDetail(activeConvId), refreshCart()]);
    } finally {
      setActionBusy(false);
    }
  };

  const handleCartMutation = async (fn: () => Promise<unknown>) => {
    setActionBusy(true);
    setError(null);
    try {
      await fn();
      // Discard stale frontend preview immediately on any cart mutation.
      setActivePreview(null);
      if (activeConvId) await loadConversationDetail(activeConvId);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Cart update failed.');
    } finally {
      setActionBusy(false);
    }
  };

  const c = convState?.constraints;
  const activeConstraintChips: string[] = [];
  if (profile) activeConstraintChips.push(`Diet: ${c?.diet_override || profile.diet}`);
  if (c?.explicit_max_total_budget) activeConstraintChips.push(`Max ₹${c.explicit_max_total_budget}`);
  if (c?.max_eta_minutes) activeConstraintChips.push(`≤ ${c.max_eta_minutes} min`);
  if (c?.cuisine) activeConstraintChips.push(c.cuisine);
  if (c?.max_spice !== null && c?.max_spice !== undefined) activeConstraintChips.push(`Spice ≤ ${c.max_spice}`);
  if (c?.min_spice !== null && c?.min_spice !== undefined) activeConstraintChips.push(`Spice ≥ ${c.min_spice}`);
  if (c?.quantity && c.quantity > 1) activeConstraintChips.push(`Qty ${c.quantity}`);

  const rightPanelContent = (
    <div className="space-y-4">
      {activeConstraintChips.length > 0 && (
        <div className="rounded-xl border border-neutral-200 bg-white p-3">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-neutral-500">
            Active Constraints
          </h3>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {activeConstraintChips.map((chip) => (
              <span
                key={chip}
                className="rounded-full bg-orange-50 px-2.5 py-0.5 text-[11px] font-medium text-[#EA580C]"
              >
                {chip}
              </span>
            ))}
          </div>
        </div>
      )}

      {activePassport && <SafetyPassport passport={activePassport} />}

      <CartPanel
        cart={cart}
        preview={activePreview}
        pendingConsent={convState?.pending_consent ?? null}
        busy={actionBusy || streaming}
        onUpdateQty={(dishId, qty) => void handleCartMutation(() => updateQty(dishId, qty))}
        onRemove={(dishId) => void handleCartMutation(() => removeItem(dishId))}
        onClear={() => void handleCartMutation(() => clearAll())}
        onPreview={() => void handleCartPreview()}
        onApproveHighValue={(cid, hv, b) => void handleApproveHighValue(cid, hv, b)}
        onConfirmOrder={(cid) => void handleConfirmOrder(cid)}
      />
    </div>
  );

  return (
    <div className="flex h-[calc(100vh-3.5rem)] min-h-0">
      {/* Central Wide Chat Workspace (3-column layout: AppShell nav | Chat | Safety & Cart) */}
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="relative flex items-center justify-between gap-2 border-b border-neutral-200 bg-white px-4 py-2">
          <div className="flex items-center gap-2 min-w-0">
            <button
              type="button"
              onClick={() => void createNewConversation()}
              className="inline-flex shrink-0 items-center gap-1.5 rounded-lg bg-[#EA580C] px-2.5 py-1.5 text-xs font-semibold text-white hover:bg-[#C2410C]"
            >
              <MessageSquarePlus className="h-3.5 w-3.5" aria-hidden="true" />
              New Chat
            </button>
            {conversations.length > 0 && (
              <button
                type="button"
                onClick={() => setHistoryOpen((v) => !v)}
                aria-expanded={historyOpen}
                className="inline-flex min-w-0 items-center gap-1 rounded-lg border border-neutral-200 bg-neutral-50 px-2.5 py-1.5 text-xs font-medium text-neutral-700 hover:bg-neutral-100"
              >
                <span className="truncate max-w-[160px] sm:max-w-[260px]">
                  {conversations.find((c) => c.id === activeConvId)?.title ?? 'Recent chats'}
                </span>
                <ChevronDown className="h-3.5 w-3.5 shrink-0 text-neutral-400" aria-hidden="true" />
              </button>
            )}
          </div>
          <button
            type="button"
            onClick={() => setMobilePanelOpen(true)}
            className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-neutral-200 px-2.5 py-1.5 text-xs font-medium text-neutral-700 lg:hidden"
          >
            <ShieldCheck className="h-3.5 w-3.5 text-[#EA580C]" />
            Safety &amp; Cart
            <ShoppingBag className="ml-0.5 h-3.5 w-3.5 text-neutral-500" />
          </button>

          {historyOpen && (
            <div className="absolute left-4 top-12 z-30 w-72 max-w-[90vw] rounded-xl border border-neutral-200 bg-white p-2 shadow-lg">
              <div className="mb-1 px-2 text-[10px] font-semibold uppercase tracking-wide text-neutral-400">
                Recent Conversations
              </div>
              <ul className="max-h-64 space-y-0.5 overflow-y-auto">
                {conversations.map((conv) => (
                  <li
                    key={conv.id}
                    className={`group flex items-center justify-between rounded-lg px-2.5 py-1.5 text-xs ${
                      conv.id === activeConvId
                        ? 'bg-orange-50 font-semibold text-[#EA580C]'
                        : 'text-neutral-700 hover:bg-neutral-100'
                    }`}
                  >
                    <button
                      type="button"
                      className="min-w-0 flex-1 truncate text-left"
                      onClick={() => {
                        setActiveConvId(conv.id);
                        setHistoryOpen(false);
                      }}
                    >
                      {conv.title}
                    </button>
                    <button
                      type="button"
                      aria-label={`Delete conversation ${conv.title}`}
                      onClick={() => void handleDeleteConversation(conv.id)}
                      className="ml-1 rounded p-0.5 text-neutral-400 hover:text-red-700"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>

        <div ref={scrollRef} className="flex-1 overflow-y-auto px-4 py-5 space-y-4">
          {messages.length === 0 && !liveTurn && (
            <div className="mx-auto mt-8 max-w-xl rounded-2xl border border-neutral-200 bg-white p-6 text-center shadow-[0_2px_10px_rgba(0,0,0,0.03)]">
              <div className="mx-auto flex justify-center">
                <BrandMark size={44} />
              </div>
              <h2 className="mt-3 text-lg font-bold text-neutral-900">
                What would you like to eat today?
              </h2>
              <p className="mt-1 text-xs text-neutral-600">
                Tell Genie your craving, spice level, or budget. Every match is checked against your
                diet and allergen exclusions in code.
              </p>
              <div className="mt-5 grid gap-2.5 text-left sm:grid-cols-2">
                {[
                  {
                    icon: Wallet,
                    title: 'Budget-friendly meals',
                    desc: 'Tasty safe options under ₹250',
                    prompt: 'Find budget-friendly meals under ₹250 matching my diet and allergens.',
                  },
                  {
                    icon: Clock,
                    title: 'Quick delivery',
                    desc: 'Arriving within 25 minutes',
                    prompt: 'Show me safe dishes that can be delivered within 25 minutes.',
                  },
                  {
                    icon: ShieldCheck,
                    title: 'Match my dietary preferences',
                    desc: `Tailored for ${profile?.diet ?? 'your'} profile`,
                    prompt: 'Recommend top-rated dishes that strictly match my dietary preferences and allergen exclusions.',
                  },
                  {
                    icon: Compass,
                    title: 'Discover something new',
                    desc: 'Hinglish: "300 rupaye ke andar teekha veg"',
                    prompt: '300 rupaye ke andar teekha veg khana 30 minute ke andar dikhao, no peanuts.',
                  },
                ].map(({ icon: Icon, title, desc, prompt }) => (
                  <button
                    key={title}
                    type="button"
                    onClick={() => void sendMessageText(prompt)}
                    className="flex items-start gap-2.5 rounded-xl border border-neutral-200 bg-neutral-50/70 p-3 text-left transition-colors hover:border-[#EA580C] hover:bg-orange-50/40"
                  >
                    <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-orange-100 text-[#EA580C]">
                      <Icon className="h-3.5 w-3.5" aria-hidden="true" />
                    </span>
                    <div className="min-w-0">
                      <div className="text-xs font-semibold text-neutral-900">{title}</div>
                      <div className="text-[11px] text-neutral-500">{desc}</div>
                    </div>
                  </button>
                ))}
              </div>
              <div className="mt-3 flex flex-wrap justify-center gap-2">
                <button
                  type="button"
                  onClick={() =>
                    void sendMessageText(
                      'Plan a group dinner for 3 people: 1 Jain, 1 veg with peanut allergy, and 1 nonveg, shared budget under ₹900 from one restaurant.',
                    )
                  }
                  className="rounded-full border border-orange-200 bg-orange-50/70 px-3 py-1 text-[11px] font-medium text-[#C2410C] hover:border-[#EA580C] hover:bg-orange-50"
                >
                  Try group order: 3 people, mixed diets, ₹900 budget
                </button>
              </div>
              <p className="mt-3 inline-flex items-center gap-1 text-[11px] text-neutral-400">
                <Sparkles className="h-3 w-3 text-[#EA580C]" aria-hidden="true" />
                Chat in English, Hindi, or Hinglish · Orders always require your explicit confirmation.
              </p>
            </div>
          )}

          {messages.map((msg) => (
            <div
              key={msg.id}
              className={`flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}
            >
              <div
                className={`max-w-[92%] space-y-2.5 sm:max-w-[82%] ${
                  msg.role === 'user'
                    ? 'rounded-2xl bg-[#EA580C] px-4 py-2.5 text-sm text-white'
                    : 'w-full'
                }`}
              >
                {msg.role === 'user' ? (
                  <p className="whitespace-pre-wrap">{msg.content}</p>
                ) : (
                  <>
                    <div className="rounded-2xl border border-neutral-200 bg-white px-4 py-3">
                      <SafeMarkdown content={msg.content} />
                    </div>
                    {msg.metadata?.tool_traces && (
                      <ToolTracePanel traces={msg.metadata.tool_traces} />
                    )}
                    {msg.metadata?.recommendations && msg.metadata.recommendations.length > 0 && (
                      <div className="grid gap-2.5 sm:grid-cols-2">
                        {msg.metadata.recommendations.map((rec) => (
                          <RecommendationCard
                            key={rec.dish_id}
                            recommendation={rec}
                            disabled={streaming || actionBusy}
                            activeCartRestaurantId={cart?.items.length ? cart.restaurant_id : null}
                            activeCartRestaurantName={cart?.items.length ? cart.restaurant_name : null}
                            onAdd={(dishId, qty) =>
                              void sendMessageText(
                                `Add ${qty} of ${rec.dish_name} (${dishId}) to my cart.`,
                              )
                            }
                            onRequestAlternative={(dishName) =>
                              void sendMessageText(`Suggest a safe alternative to ${dishName}.`)
                            }
                          />
                        ))}
                      </div>
                    )}
                    {msg.metadata?.trade_off_proposals &&
                      msg.metadata.trade_off_proposals.length > 0 && (
                        <div className="space-y-2">
                          {msg.metadata.trade_off_proposals.map((prop, idx) => (
                            <TradeOffCard
                              key={`${prop.relaxed_constraint}-${idx}`}
                              proposal={prop}
                              index={idx}
                              disabled={streaming || actionBusy}
                              onAccept={(i) => void handleAcceptTradeOff(i)}
                            />
                          ))}
                        </div>
                      )}
                    {msg.metadata?.metrics && msg.metadata.metrics.model_calls > 0 && (
                      <p className="text-[10px] text-neutral-400">
                        {msg.metadata.metrics.model_used} · {msg.metadata.metrics.model_calls} model call(s) ·{' '}
                        {msg.metadata.metrics.tool_calls} tool call(s) · {msg.metadata.metrics.total_tokens} tokens ·{' '}
                        {Math.round(msg.metadata.metrics.latency_ms)} ms
                      </p>
                    )}
                  </>
                )}
              </div>
            </div>
          ))}

          {liveTurn && (
            <div className="space-y-2.5">
              <div className="flex items-start gap-2 rounded-2xl border border-orange-200 bg-orange-50/50 px-4 py-3 text-sm text-neutral-800">
                <Loader2 className="mt-0.5 h-4 w-4 shrink-0 animate-spin text-[#EA580C]" aria-hidden="true" />
                {liveTurn.text ? (
                  <SafeMarkdown content={liveTurn.text} />
                ) : (
                  <span>Checking safe catalogue options…</span>
                )}
              </div>
              <ToolTracePanel traces={liveTurn.traces} />
              {liveTurn.recommendations.length > 0 && (
                <div className="grid gap-2.5 sm:grid-cols-2">
                  {liveTurn.recommendations.map((rec) => (
                    <RecommendationCard key={rec.dish_id} recommendation={rec} disabled />
                  ))}
                </div>
              )}
              {liveTurn.tradeOffs.length > 0 && (
                <div className="space-y-2">
                  {liveTurn.tradeOffs.map((prop, idx) => (
                    <TradeOffCard
                      key={`${prop.relaxed_constraint}-${idx}`}
                      proposal={prop}
                      index={idx}
                      disabled
                      onAccept={() => undefined}
                    />
                  ))}
                </div>
              )}
            </div>
          )}
        </div>

        {error && (
          <div
            role="alert"
            className="mx-4 mb-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-800"
          >
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="border-t border-neutral-200 bg-white p-3 space-y-2">
          {voice.listening && (
            <div
              role="status"
              aria-live="polite"
              className="flex items-center justify-between gap-2 rounded-lg border border-orange-200 bg-orange-50 px-3 py-1.5 text-xs text-[#C2410C]"
            >
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-full bg-[#EA580C] animate-pulse" aria-hidden="true" />
                Listening ({voice.language === 'hi-IN' ? 'Hindi' : 'English IN'})… Review text before sending.
              </span>
              <button
                type="button"
                onClick={voice.stop}
                className="font-semibold underline hover:text-neutral-900"
              >
                Stop
              </button>
            </div>
          )}
          {voice.error && (
            <div
              role="alert"
              className="flex items-center justify-between gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-1.5 text-xs text-amber-900"
            >
              <span>{voice.error}</span>
              <button
                type="button"
                aria-label="Dismiss voice input error"
                onClick={voice.clearError}
                className="rounded p-0.5 hover:bg-amber-100"
              >
                <X className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            </div>
          )}
          <div className="flex items-center gap-2">
            <input
              type="text"
              value={input}
              onChange={(e) => {
                setInput(e.target.value);
                if (voice.error) voice.clearError();
              }}
              disabled={streaming}
              placeholder="Ask Genie for food, modify quantity, swap a dish, or preview order…"
              className="min-w-0 flex-1 rounded-xl border border-neutral-300 px-3.5 py-2.5 text-sm disabled:bg-neutral-50"
            />
            <select
              aria-label="Voice input language"
              value={voice.language}
              onChange={(e) => voice.setLanguage(e.target.value as SpeechLanguage)}
              disabled={streaming || !voice.supported}
              title={
                voice.supported
                  ? 'Select voice recognition language'
                  : 'Voice input is not supported in this browser'
              }
              className="rounded-xl border border-neutral-300 bg-white px-2 py-2.5 text-xs font-medium text-neutral-700 disabled:bg-neutral-50 disabled:text-neutral-400"
            >
              <option value="en-IN">EN</option>
              <option value="hi-IN">HI</option>
            </select>
            <button
              type="button"
              onClick={handleToggleVoice}
              disabled={streaming || !voice.supported}
              aria-label={voice.listening ? 'Stop voice input' : 'Start voice input'}
              aria-pressed={voice.listening}
              title={
                !voice.supported
                  ? 'Voice input is not supported in this browser'
                  : voice.listening
                    ? 'Stop voice input'
                    : 'Start voice input'
              }
              className={`inline-flex shrink-0 items-center justify-center rounded-xl border px-3 py-2.5 text-sm transition-colors disabled:opacity-50 ${
                voice.listening
                  ? 'border-[#EA580C] bg-orange-50 text-[#EA580C]'
                  : 'border-neutral-300 bg-white text-neutral-700 hover:bg-neutral-100'
              }`}
            >
              {!voice.supported ? (
                <MicOff className="h-4 w-4" aria-hidden="true" />
              ) : voice.listening ? (
                <Square className="h-4 w-4 fill-current" aria-hidden="true" />
              ) : (
                <Mic className="h-4 w-4" aria-hidden="true" />
              )}
            </button>
            {streaming ? (
              <button
                type="button"
                onClick={() => abortRef.current?.abort()}
                className="rounded-xl border border-neutral-300 px-3.5 py-2.5 text-xs font-semibold text-neutral-700 hover:bg-neutral-100"
              >
                Stop
              </button>
            ) : (
              <button
                type="submit"
                disabled={!input.trim()}
                aria-label="Send message"
                className="inline-flex items-center gap-1.5 rounded-xl bg-[#EA580C] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#C2410C] disabled:opacity-50"
              >
                <Send className="h-4 w-4" aria-hidden="true" />
              </button>
            )}
          </div>
        </form>
      </div>

      {/* Right Contextual Panel (desktop) */}
      <aside className="hidden w-80 shrink-0 overflow-y-auto border-l border-neutral-200 bg-neutral-50/70 p-3.5 lg:block">
        {rightPanelContent}
      </aside>

      {/* Mobile Safety & Cart Drawer */}
      {mobilePanelOpen && (
        <div className="fixed inset-0 z-40 flex justify-end lg:hidden">
          <div
            className="fixed inset-0 bg-black/30"
            onClick={() => setMobilePanelOpen(false)}
            aria-hidden="true"
          />
          <div className="relative z-50 h-full w-full max-w-sm overflow-y-auto bg-[#F7F7F5] p-4 shadow-xl">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-sm font-bold text-neutral-900">Safety Passport &amp; Cart</h2>
              <button
                type="button"
                aria-label="Close Safety and Cart drawer"
                onClick={() => setMobilePanelOpen(false)}
                className="rounded-lg p-1 hover:bg-neutral-200"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            {rightPanelContent}
          </div>
        </div>
      )}
    </div>
  );
};
