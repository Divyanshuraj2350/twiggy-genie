import React, { useState } from 'react';
import { AlertTriangle } from 'lucide-react';
import type { TradeOffProposal } from '../types/api';
import { FoodImage } from './FoodImage';
import { SafetyPassport } from './SafetyPassport';

interface TradeOffCardProps {
  proposal: TradeOffProposal;
  index: number;
  onAccept: (index: number) => void;
  disabled?: boolean;
}

export const TradeOffCard: React.FC<TradeOffCardProps> = ({
  proposal,
  index,
  onAccept,
  disabled = false,
}) => {
  const [showPassport, setShowPassport] = useState(false);

  return (
    <article className="rounded-xl border border-amber-300 bg-amber-50/60 p-3.5">
      <div className="flex items-start gap-2">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" aria-hidden="true" />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h4 className="text-xs font-semibold uppercase tracking-wide text-amber-900">
              Proposed Trade-Off — {proposal.relaxed_constraint.replace(/_/g, ' ')}
            </h4>
            <span className="rounded-full bg-amber-200/80 px-2 py-0.5 text-[10px] font-semibold text-amber-950">
              Requires Acceptance
            </span>
          </div>
          <p className="mt-1 text-xs text-amber-950">{proposal.explanation}</p>
          <p className="mt-1 text-[11px] font-medium text-amber-800">
            Original: {String(proposal.original_value)} → Proposed: {String(proposal.proposed_value)} (
            {proposal.delta_summary})
          </p>
          <div className="mt-2 flex items-center gap-2.5 rounded-lg border border-amber-200 bg-white p-2 text-xs">
            <FoodImage
              dishName={proposal.recommendation.dish_name}
              vegType={proposal.recommendation.veg_type}
              jainFriendly={proposal.recommendation.jain_friendly}
              className="h-12 w-12 shrink-0"
              thumbnail
            />
            <div className="min-w-0">
              <div className="truncate font-semibold text-neutral-900">{proposal.recommendation.dish_name}</div>
              <div className="text-neutral-600">
                {proposal.recommendation.restaurant_name} · ₹{proposal.recommendation.unit_price} ·{' '}
                {proposal.recommendation.eta_minutes} min · Spice {proposal.recommendation.spice_level}/5
              </div>
              <div className="text-[10px] text-neutral-400">Representative dish photo</div>
            </div>
          </div>
          <div className="mt-2.5 flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={disabled}
              onClick={() => onAccept(index)}
              className="rounded-lg bg-amber-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-amber-800 disabled:opacity-50"
            >
              Accept Alternative
            </button>
            <button
              type="button"
              onClick={() => setShowPassport((v) => !v)}
              className="rounded-lg border border-amber-300 bg-white px-2.5 py-1.5 text-xs font-medium text-amber-900 hover:bg-amber-50"
            >
              {showPassport ? 'Hide Proposed Passport' : 'View Proposed Passport'}
            </button>
          </div>
          {showPassport && (
            <div className="mt-2.5">
              <SafetyPassport passport={proposal.safety_passport} compact />
            </div>
          )}
        </div>
      </div>
    </article>
  );
};
