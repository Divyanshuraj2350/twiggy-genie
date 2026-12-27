import React, { useState } from 'react';
import { Ban, CheckCircle2, ChevronDown, ChevronRight, Loader2, Wrench, XCircle } from 'lucide-react';
import type { ToolTraceEvent } from '../types/api';

const TOOL_LABELS: Record<string, string> = {
  search_restaurants: 'Search Restaurants',
  get_menu: 'View Menu',
  add_to_cart: 'Add to Cart',
  view_cart: 'Check Cart',
  update_cart_item: 'Update Quantity',
  remove_from_cart: 'Remove Item',
  swap_cart_item: 'Swap Dish',
  clear_cart: 'Clear Cart',
  preview_order: 'Preview Order',
  place_order: 'Place Order',
  track_order: 'Track Order',
  cancel_order: 'Cancel Order',
};

function formatLatency(ms: number | null): string | null {
  if (ms === null || Number.isNaN(ms)) return null;
  if (ms >= 1000) return `${(ms / 1000).toFixed(2)}s`;
  return `${Math.round(ms)} ms`;
}

interface ToolTracePanelProps {
  traces: ToolTraceEvent[];
}

export const ToolTracePanel: React.FC<ToolTracePanelProps> = ({ traces }) => {
  const [open, setOpen] = useState(false);

  if (traces.length === 0) return null;

  return (
    <div className="mt-1.5 rounded-lg border border-neutral-200 bg-neutral-50/80 text-xs">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center justify-between rounded-lg px-3 py-1.5 text-left font-medium text-neutral-600 hover:bg-neutral-100"
        aria-expanded={open}
      >
        <span className="flex items-center gap-1.5">
          <Wrench className="h-3.5 w-3.5 text-neutral-400" aria-hidden="true" />
          Activity log ({traces.length} step{traces.length === 1 ? '' : 's'})
        </span>
        {open ? (
          <ChevronDown className="h-3.5 w-3.5 text-neutral-400" aria-hidden="true" />
        ) : (
          <ChevronRight className="h-3.5 w-3.5 text-neutral-400" aria-hidden="true" />
        )}
      </button>

      {open && (
        <ul className="divide-y divide-neutral-200 border-t border-neutral-200 px-3 py-1">
          {traces.map((t) => {
            const label = TOOL_LABELS[t.tool_name] ?? t.tool_name.replace(/_/g, ' ');
            const latency = formatLatency(t.latency_ms);
            return (
              <li key={t.call_id} className="py-2">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 text-[11px] font-semibold text-neutral-800">
                    {t.status === 'started' && (
                      <Loader2 className="h-3.5 w-3.5 animate-spin text-[#EA580C]" aria-hidden="true" />
                    )}
                    {t.status === 'succeeded' && (
                      <CheckCircle2 className="h-3.5 w-3.5 text-green-700" aria-hidden="true" />
                    )}
                    {t.status === 'blocked' && (
                      <Ban className="h-3.5 w-3.5 text-amber-700" aria-hidden="true" />
                    )}
                    {t.status === 'error' && (
                      <XCircle className="h-3.5 w-3.5 text-red-700" aria-hidden="true" />
                    )}
                    <span>{label}</span>
                    <span
                      className={`rounded px-1.5 py-0.5 text-[10px] font-semibold capitalize ${
                        t.status === 'succeeded'
                          ? 'bg-green-100 text-green-800'
                          : t.status === 'blocked'
                            ? 'bg-amber-100 text-amber-900'
                            : t.status === 'error'
                              ? 'bg-red-100 text-red-800'
                              : 'bg-orange-100 text-orange-800'
                      }`}
                    >
                      {t.status === 'started' ? 'running' : t.status}
                    </span>
                  </div>
                  {latency && <span className="text-[11px] text-neutral-500">{latency}</span>}
                </div>
                {t.result_summary && (
                  <p className="mt-1 text-[11px] text-neutral-600">{t.result_summary}</p>
                )}
                {t.error_message && t.error_message !== t.result_summary && (
                  <p className="mt-1 text-[11px] text-red-700">{t.error_message}</p>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
};
