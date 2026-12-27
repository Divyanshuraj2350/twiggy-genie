import React from 'react';
import { CheckCircle2, Circle, XCircle } from 'lucide-react';
import { LIFECYCLE_STEPS } from '../lib/constants';
import type { OrderLifecycleStatus } from '../types/api';

interface OrderTimelineProps {
  status: OrderLifecycleStatus | string;
}

export const OrderTimeline: React.FC<OrderTimelineProps> = ({ status }) => {
  if (status === 'CANCELLED') {
    return (
      <div className="flex items-center gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs font-semibold text-red-800">
        <XCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
        Order Cancelled
      </div>
    );
  }

  const currentIdx = Math.max(
    0,
    LIFECYCLE_STEPS.findIndex((s) => s.status === status),
  );

  return (
    <ol className="flex flex-wrap items-center gap-2 sm:gap-3" aria-label="Order progress timeline">
      {LIFECYCLE_STEPS.map((step, idx) => {
        const done = idx <= currentIdx;
        const active = idx === currentIdx;
        return (
          <li key={step.status} className="flex items-center gap-1.5 text-xs">
            {done ? (
              <CheckCircle2
                className={`h-4 w-4 shrink-0 ${active ? 'text-[#EA580C]' : 'text-green-700'}`}
                aria-hidden="true"
              />
            ) : (
              <Circle className="h-4 w-4 shrink-0 text-neutral-300" aria-hidden="true" />
            )}
            <span
              className={
                active
                  ? 'font-semibold text-[#EA580C]'
                  : done
                    ? 'font-medium text-neutral-800'
                    : 'text-neutral-400'
              }
            >
              {step.label}
            </span>
            {idx < LIFECYCLE_STEPS.length - 1 && (
              <span className="hidden text-neutral-300 sm:inline" aria-hidden="true">
                →
              </span>
            )}
          </li>
        );
      })}
    </ol>
  );
};
