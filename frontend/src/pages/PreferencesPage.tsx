import React, { useEffect, useState } from 'react';
import { Flame, Heart, Utensils } from 'lucide-react';
import { FoodImage } from '../components/FoodImage';
import { useAuth } from '../context/AuthContext';
import { api } from '../lib/api';
import type { PreferenceMemorySummary } from '../types/api';

export const PreferencesPage: React.FC = () => {
  const { token } = useAuth();
  const [prefs, setPrefs] = useState<PreferenceMemorySummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!token) return;
    setLoading(true);
    api
      .getPreferences(token)
      .then((res) => {
        setPrefs(res);
        setError(null);
      })
      .catch((err) => setError(err instanceof Error ? err.message : 'Could not load preferences.'))
      .finally(() => setLoading(false));
  }, [token]);

  return (
    <div className="mx-auto max-w-4xl space-y-5 p-4 sm:p-6">
      <div>
        <h1 className="text-xl font-bold text-neutral-900">My Preferences</h1>
        <p className="text-xs text-neutral-600">
          Soft preferences aggregated deterministically from your past non-cancelled orders. They
          never override your diet, allergens, or explicit hard budget limits.
        </p>
      </div>

      {error && (
        <div role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-800">
          {error}
        </div>
      )}

      {loading ? (
        <p className="text-xs text-neutral-500">Loading preference memory…</p>
      ) : !prefs || !prefs.has_history ? (
        <div className="rounded-xl border border-neutral-200 bg-white p-8 text-center">
          <Heart className="mx-auto h-7 w-7 text-neutral-300" aria-hidden="true" />
          <h2 className="mt-2 text-sm font-semibold text-neutral-900">No order history yet</h2>
          <p className="mt-1 text-xs text-neutral-500">
            Once you place orders, Twiggy Genie summarizes your favorite cuisines, dishes, typical
            spend, and spice level here.
          </p>
          {prefs && prefs.excluded_cancelled_orders > 0 && (
            <p className="mt-2 text-[11px] text-neutral-400">
              {prefs.excluded_cancelled_orders} cancelled order(s) excluded from preference memory.
            </p>
          )}
        </div>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="rounded-xl border border-neutral-200 bg-white p-4">
            <h2 className="text-xs font-semibold uppercase tracking-wide text-neutral-500">
              Summary
            </h2>
            <dl className="mt-3 space-y-2 text-sm">
              <div className="flex justify-between">
                <dt className="text-neutral-600">Contributing Orders</dt>
                <dd className="font-semibold text-neutral-900">{prefs.contributing_orders}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-neutral-600">Excluded Cancelled</dt>
                <dd className="font-semibold text-neutral-900">{prefs.excluded_cancelled_orders}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-neutral-600">Typical Spend</dt>
                <dd className="font-semibold text-neutral-900">
                  {prefs.average_order_total !== null ? `₹${prefs.average_order_total}` : '—'}
                </dd>
              </div>
              <div className="flex justify-between">
                <dt className="flex items-center gap-1 text-neutral-600">
                  <Flame className="h-3.5 w-3.5 text-[#EA580C]" />
                  Typical Spice
                </dt>
                <dd className="font-semibold text-neutral-900">
                  {prefs.typical_spice_level !== null ? `${prefs.typical_spice_level}/5` : '—'}
                </dd>
              </div>
            </dl>
          </div>

          <div className="rounded-xl border border-neutral-200 bg-white p-4">
            <h2 className="text-xs font-semibold uppercase tracking-wide text-neutral-500">
              Top Cuisines
            </h2>
            <ul className="mt-3 space-y-2 text-sm">
              {prefs.preferred_cuisines.map((c) => (
                <li key={c.cuisine} className="flex justify-between">
                  <span className="text-neutral-800">{c.cuisine}</span>
                  <span className="text-xs font-medium text-neutral-500">
                    {c.order_count} order(s)
                  </span>
                </li>
              ))}
            </ul>
          </div>

          <div className="rounded-xl border border-neutral-200 bg-white p-4 sm:col-span-2">
            <h2 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-neutral-500">
              <Utensils className="h-3.5 w-3.5 text-[#EA580C]" />
              Frequently Ordered Dishes
            </h2>
            <ul className="mt-3 divide-y divide-neutral-100 text-sm">
              {prefs.frequent_dishes.map((d) => (
                <li key={`${d.restaurant_id}-${d.dish_id}`} className="flex items-center justify-between gap-3 py-2">
                  <div className="flex items-center gap-2.5 min-w-0">
                    <FoodImage dishName={d.dish_name} className="h-10 w-10 shrink-0" thumbnail />
                    <div className="min-w-0">
                      <div className="truncate font-medium text-neutral-900">{d.dish_name}</div>
                      <div className="text-xs text-neutral-500">
                        {d.restaurant_id} / {d.dish_id}
                      </div>
                    </div>
                  </div>
                  <div className="text-right text-xs text-neutral-600">
                    <div>{d.total_quantity} total</div>
                    <div>{d.order_count} order(s)</div>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}
    </div>
  );
};
