import React, { useState } from 'react';
import { ChevronDown, ChevronRight, Clock, Flame, Plus, ShieldCheck, Star } from 'lucide-react';
import type { RankedDishRecommendation } from '../types/api';
import { FoodImage } from './FoodImage';
import { SafetyPassport } from './SafetyPassport';

interface RecommendationCardProps {
  recommendation: RankedDishRecommendation;
  onAdd?: (dishId: string, quantity: number) => void;
  onRequestAlternative?: (dishName: string) => void;
  disabled?: boolean;
  /** Active cart restaurant ID (if any) to flag single-restaurant cart conflicts clearly. */
  activeCartRestaurantId?: string | null;
  activeCartRestaurantName?: string | null;
}

export const RecommendationCard: React.FC<RecommendationCardProps> = ({
  recommendation: rec,
  onAdd,
  onRequestAlternative,
  disabled = false,
  activeCartRestaurantId = null,
  activeCartRestaurantName = null,
}) => {
  const [showPassport, setShowPassport] = useState(false);
  const [showDetails, setShowDetails] = useState(false);

  const differentRestaurant =
    Boolean(activeCartRestaurantId) && activeCartRestaurantId !== rec.restaurant_id;

  return (
    <article className="overflow-hidden rounded-xl border border-neutral-200 bg-white shadow-[0_1px_2px_rgba(0,0,0,0.03)] transition-shadow hover:shadow-[0_3px_10px_rgba(0,0,0,0.05)]">
      <FoodImage
        dishName={rec.dish_name}
        vegType={rec.veg_type}
        jainFriendly={rec.jain_friendly}
        className="h-32 w-full rounded-none rounded-t-xl"
      />
      <div className="p-3.5">
        <div className="flex items-start justify-between gap-2.5">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-1.5">
              <span
                className={`h-2.5 w-2.5 shrink-0 rounded-full border ${
                  rec.veg_type === 'veg'
                    ? 'border-green-700 bg-green-600'
                    : rec.veg_type === 'egg'
                      ? 'border-amber-700 bg-amber-500'
                      : 'border-red-700 bg-red-600'
                }`}
                title={`Diet type: ${rec.veg_type}`}
              />
              <h4 className="truncate text-sm font-semibold text-neutral-900">{rec.dish_name}</h4>
              {rec.jain_friendly && (
                <span className="rounded bg-green-50 px-1.5 py-0.5 text-[10px] font-semibold text-green-800">
                  Jain
                </span>
              )}
            </div>
            <p className="mt-0.5 truncate text-xs text-neutral-500">
              {rec.restaurant_name} · {rec.cuisine}
            </p>
          </div>
          <div className="shrink-0 text-right">
            <div className="text-base font-bold text-neutral-900">₹{rec.unit_price}</div>
            {rec.quantity > 1 && (
              <div className="text-[11px] text-neutral-500">
                ₹{rec.item_total_price} ({rec.quantity}×)
              </div>
            )}
          </div>
        </div>

        <div className="mt-2.5 flex flex-wrap items-center gap-3 text-xs text-neutral-700">
          <span className="inline-flex items-center gap-1 font-medium">
            <Star className="h-3.5 w-3.5 fill-amber-400 text-amber-500" aria-hidden="true" />
            {rec.dish_rating.toFixed(1)}
          </span>
          <span className="inline-flex items-center gap-1 font-medium">
            <Clock className="h-3.5 w-3.5 text-neutral-400" aria-hidden="true" />
            {rec.eta_minutes} min
          </span>
          <span className="inline-flex items-center gap-1 text-neutral-600">
            <Flame className="h-3.5 w-3.5 text-[#EA580C]" aria-hidden="true" />
            Spice {rec.spice_level}/5
          </span>
          <span
            className="ml-auto rounded-full bg-orange-50 px-2 py-0.5 text-[11px] font-semibold text-[#EA580C]"
            title={rec.score_note}
          >
            Match {Math.round(rec.score)}/100
          </span>
        </div>

        {differentRestaurant && (
          <p className="mt-2 rounded-lg border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-[11px] text-amber-900">
            Browse only — your cart has items from{' '}
            <strong>{activeCartRestaurantName ?? 'another restaurant'}</strong>. Clear your cart to
            switch restaurants.
          </p>
        )}

        <div className="mt-3 flex flex-wrap items-center gap-2">
          {onAdd && (
            <button
              type="button"
              disabled={disabled || differentRestaurant}
              onClick={() => onAdd(rec.dish_id, rec.quantity)}
              className="inline-flex items-center gap-1 rounded-lg bg-[#EA580C] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#C2410C] disabled:opacity-45"
            >
              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              {differentRestaurant ? 'Other Restaurant' : `Add${rec.quantity > 1 ? ` (${rec.quantity})` : ''}`}
            </button>
          )}
          <button
            type="button"
            onClick={() => setShowPassport((v) => !v)}
            className="inline-flex items-center gap-1 rounded-lg border border-neutral-200 bg-white px-2.5 py-1.5 text-xs font-medium text-neutral-700 hover:bg-neutral-50"
          >
            <ShieldCheck className="h-3.5 w-3.5 text-[#EA580C]" aria-hidden="true" />
            {showPassport ? 'Hide Passport' : 'Safety Passport'}
          </button>
          {onRequestAlternative && (
            <button
              type="button"
              disabled={disabled}
              onClick={() => onRequestAlternative(rec.dish_name)}
              className="rounded-lg border border-neutral-200 bg-white px-2.5 py-1.5 text-xs font-medium text-neutral-700 hover:bg-neutral-50 disabled:opacity-50"
            >
              Alternatives
            </button>
          )}
        </div>

        <button
          type="button"
          onClick={() => setShowDetails((v) => !v)}
          className="mt-2.5 flex items-center gap-1 text-[11px] font-medium text-neutral-500 hover:text-neutral-800"
          aria-expanded={showDetails}
        >
          {showDetails ? (
            <ChevronDown className="h-3 w-3" aria-hidden="true" />
          ) : (
            <ChevronRight className="h-3 w-3" aria-hidden="true" />
          )}
          Match score details
        </button>

        {showDetails && (
          <div className="mt-1.5 rounded-lg border border-neutral-100 bg-neutral-50 px-2.5 py-2 text-[11px] text-neutral-600 space-y-1">
            <p className="text-[10px] text-neutral-500">
              Deterministic match score ({rec.score.toFixed(1)}/100) — not a probability or model
              confidence.
            </p>
            {rec.explanations.map((exp, idx) => (
              <p key={idx}>• {exp}</p>
            ))}
          </div>
        )}

        {showPassport && (
          <div className="mt-3">
            <SafetyPassport passport={rec.safety_passport} />
          </div>
        )}
      </div>
    </article>
  );
};
