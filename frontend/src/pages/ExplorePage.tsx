import React, { useCallback, useEffect, useState } from 'react';
import { Clock, Search, Star, X } from 'lucide-react';
import { FoodImage } from '../components/FoodImage';
import { RecommendationCard } from '../components/RecommendationCard';
import { SafetyPassport } from '../components/SafetyPassport';
import { useAuth } from '../context/AuthContext';
import { useCart } from '../context/CartContext';
import { api } from '../lib/api';
import { CITIES, CUISINES } from '../lib/constants';
import type {
  PriorityMode,
  RestaurantMenuResponse,
  RestaurantSearchResponse,
} from '../types/api';

export const ExplorePage: React.FC = () => {
  const { token, profile } = useAuth();
  const { cart, addItem } = useCart();

  const [city, setCity] = useState(profile?.city ?? 'Bengaluru');
  const [cuisine, setCuisine] = useState('');
  const [query, setQuery] = useState('');
  const [maxBudget, setMaxBudget] = useState('');
  const [maxEta, setMaxEta] = useState('');
  const [maxSpice, setMaxSpice] = useState('');
  const [priority, setPriority] = useState<PriorityMode>('balanced');
  const [openOnly, setOpenOnly] = useState(true);

  const [data, setData] = useState<RestaurantSearchResponse | null>(null);
  const [menuData, setMenuData] = useState<RestaurantMenuResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  const runSearch = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError(null);
    try {
      const res = await api.searchRestaurants(token, {
        city: city || undefined,
        cuisine: cuisine || undefined,
        query: query.trim() || undefined,
        open_only: openOnly,
        max_total_budget: maxBudget ? Number(maxBudget) : undefined,
        max_eta: maxEta ? Number(maxEta) : undefined,
        max_spice: maxSpice !== '' ? Number(maxSpice) : undefined,
        priority,
        top_k: 6,
      });
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Search failed.');
    } finally {
      setLoading(false);
    }
  }, [token, city, cuisine, query, openOnly, maxBudget, maxEta, maxSpice, priority]);

  useEffect(() => {
    void runSearch();
  }, [runSearch]);

  const handleOpenMenu = async (restaurantId: string) => {
    if (!token) return;
    setError(null);
    try {
      const m = await api.getMenu(token, restaurantId, false);
      setMenuData(m);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load menu.');
    }
  };

  const handleAdd = async (dishId: string, dishName: string, qty = 1) => {
    setError(null);
    setFeedback(null);
    try {
      await addItem(dishId, qty);
      setFeedback(`Added ${dishName} to your cart.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not add dish.');
    }
  };

  return (
    <div className="mx-auto max-w-6xl space-y-5 p-4 sm:p-6">
      <div>
        <h1 className="text-xl font-bold text-neutral-900">Explore Food</h1>
        <p className="text-xs text-neutral-600">
          Deterministic safety filtering &amp; ranking based on your profile ({profile?.diet}
          {profile?.allergens.length ? `, excluding ${profile.allergens.join(', ')}` : ''}).
        </p>
      </div>

      {/* Filters */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void runSearch();
        }}
        className="grid gap-3 rounded-xl border border-neutral-200 bg-white p-4 sm:grid-cols-2 lg:grid-cols-4"
      >
        <input
          type="text"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search dish or restaurant…"
          className="rounded-lg border border-neutral-300 px-3 py-2 text-xs"
        />
        <select
          value={city}
          onChange={(e) => setCity(e.target.value)}
          className="rounded-lg border border-neutral-300 bg-white px-2.5 py-2 text-xs"
        >
          {CITIES.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </select>
        <select
          value={cuisine}
          onChange={(e) => setCuisine(e.target.value)}
          className="rounded-lg border border-neutral-300 bg-white px-2.5 py-2 text-xs"
        >
          <option value="">All cuisines</option>
          {CUISINES.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </select>
        <select
          value={priority}
          onChange={(e) => setPriority(e.target.value as PriorityMode)}
          className="rounded-lg border border-neutral-300 bg-white px-2.5 py-2 text-xs"
        >
          <option value="balanced">Sort: Balanced</option>
          <option value="cheapest">Sort: Cheapest</option>
          <option value="fastest">Sort: Fastest</option>
          <option value="highest_rated">Sort: Highest Rated</option>
        </select>
        <input
          type="number"
          min={1}
          value={maxBudget}
          onChange={(e) => setMaxBudget(e.target.value)}
          placeholder="Max budget (₹)"
          className="rounded-lg border border-neutral-300 px-3 py-2 text-xs"
        />
        <input
          type="number"
          min={1}
          value={maxEta}
          onChange={(e) => setMaxEta(e.target.value)}
          placeholder="Max ETA (min)"
          className="rounded-lg border border-neutral-300 px-3 py-2 text-xs"
        />
        <select
          value={maxSpice}
          onChange={(e) => setMaxSpice(e.target.value)}
          className="rounded-lg border border-neutral-300 bg-white px-2.5 py-2 text-xs"
        >
          <option value="">Any spice (0–5)</option>
          {[0, 1, 2, 3, 4, 5].map((s) => (
            <option key={s} value={s}>
              Max spice ≤ {s}
            </option>
          ))}
        </select>
        <div className="flex items-center justify-between gap-2">
          <label className="flex items-center gap-1.5 text-xs text-neutral-700">
            <input
              type="checkbox"
              checked={openOnly}
              onChange={(e) => setOpenOnly(e.target.checked)}
            />
            Open only
          </label>
          <button
            type="submit"
            disabled={loading}
            className="inline-flex items-center gap-1 rounded-lg bg-[#EA580C] px-3 py-2 text-xs font-semibold text-white hover:bg-[#C2410C]"
          >
            <Search className="h-3.5 w-3.5" />
            Search
          </button>
        </div>
      </form>

      {error && (
        <div role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-800">
          {error}
        </div>
      )}
      {feedback && (
        <div className="rounded-lg border border-green-200 bg-green-50 px-3 py-2 text-xs text-green-800">
          {feedback}
        </div>
      )}

      {data && data.top_recommendations.length > 0 && (
        <section className="space-y-2.5">
          <h2 className="text-sm font-semibold text-neutral-900">Top Ranked Safe Dishes</h2>
          <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
            {data.top_recommendations.map((rec) => (
              <RecommendationCard
                key={rec.dish_id}
                recommendation={rec}
                activeCartRestaurantId={cart?.items.length ? cart.restaurant_id : null}
                activeCartRestaurantName={cart?.items.length ? cart.restaurant_name : null}
                onAdd={(dishId, qty) => void handleAdd(dishId, rec.dish_name, qty)}
              />
            ))}
          </div>
        </section>
      )}

      {data && (
        <section className="space-y-2.5">
          <h2 className="text-sm font-semibold text-neutral-900">
            Restaurants ({data.total})
          </h2>
          {data.results.length === 0 ? (
            <p className="rounded-xl border border-neutral-200 bg-white p-6 text-center text-xs text-neutral-500">
              No restaurants matched all constraints. Try Genie Chat for guided trade-off proposals.
            </p>
          ) : (
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {data.results.slice(0, 18).map((r) => (
                <article
                  key={r.id}
                  className="rounded-xl border border-neutral-200 bg-white p-4 space-y-2"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <h3 className="text-sm font-semibold text-neutral-900">{r.name}</h3>
                      <p className="text-xs text-neutral-500">
                        {r.cuisine} · {r.city} · {r.id}
                      </p>
                    </div>
                    <span
                      className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                        r.is_open ? 'bg-green-100 text-green-800' : 'bg-red-100 text-red-800'
                      }`}
                    >
                      {r.is_open ? 'Open' : 'Closed'}
                    </span>
                  </div>
                  <div className="flex items-center gap-3 text-xs text-neutral-600">
                    <span className="inline-flex items-center gap-1">
                      <Star className="h-3.5 w-3.5 text-amber-500" />
                      {r.rating.toFixed(1)}
                    </span>
                    <span className="inline-flex items-center gap-1">
                      <Clock className="h-3.5 w-3.5 text-neutral-400" />
                      {r.estimated_eta_minutes} min
                    </span>
                    <span>{r.matching_dish_count} safe dish(es)</span>
                  </div>
                  <button
                    type="button"
                    onClick={() => void handleOpenMenu(r.id)}
                    className="w-full rounded-lg border border-neutral-200 py-1.5 text-xs font-medium text-neutral-700 hover:bg-neutral-50"
                  >
                    View Menu
                  </button>
                </article>
              ))}
            </div>
          )}
        </section>
      )}

      {/* Restaurant Menu Modal */}
      {menuData && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={`${menuData.restaurant.name} menu`}
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
        >
          <div className="max-h-[85vh] w-full max-w-2xl overflow-y-auto rounded-2xl bg-white p-5 shadow-xl">
            <div className="flex items-start justify-between border-b border-neutral-100 pb-3">
              <div>
                <h2 className="text-base font-bold text-neutral-900">
                  {menuData.restaurant.name}{' '}
                  {!menuData.restaurant.is_open && (
                    <span className="ml-2 rounded-full bg-red-100 px-2 py-0.5 text-xs font-semibold text-red-800">
                      Closed — Ordering unavailable
                    </span>
                  )}
                </h2>
                <p className="text-xs text-neutral-500">
                  {menuData.restaurant.cuisine} · {menuData.restaurant.open_hours} ·{' '}
                  {menuData.restaurant.estimated_eta_minutes} min ETA
                </p>
              </div>
              <button
                type="button"
                aria-label="Close menu"
                onClick={() => setMenuData(null)}
                className="rounded-lg p-1 hover:bg-neutral-100"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <ul className="mt-3 divide-y divide-neutral-100">
              {menuData.dishes.map((d) => (
                <li key={d.id} className="space-y-2 py-3">
                  <div className="flex items-start justify-between gap-3">
                    <FoodImage
                      dishName={d.name}
                      vegType={d.veg_type}
                      jainFriendly={d.jain_friendly}
                      className="h-14 w-14 shrink-0"
                      thumbnail
                    />
                    <div className="min-w-0 flex-1">
                      <div className="text-sm font-semibold text-neutral-900">{d.name}</div>
                      <div className="text-xs text-neutral-500">
                        {d.veg_type}
                        {d.jain_friendly ? ' · Jain' : ''} · Spice {d.spice_level}/5 · ₹{d.price} ·{' '}
                        {d.eta_minutes} min
                      </div>
                      {!d.is_safe && d.safety_violations.length > 0 && (
                        <p className="mt-1 text-[11px] font-medium text-red-700">
                          Blocked: {d.safety_violations.join('; ')}
                        </p>
                      )}
                    </div>
                    <button
                      type="button"
                      disabled={!menuData.restaurant.is_open || !d.is_safe}
                      onClick={() => void handleAdd(d.id, d.name, 1)}
                      className="rounded-lg bg-[#EA580C] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#C2410C] disabled:opacity-40"
                    >
                      Add
                    </button>
                  </div>
                  {d.safety_passport && <SafetyPassport passport={d.safety_passport} compact />}
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}
    </div>
  );
};
