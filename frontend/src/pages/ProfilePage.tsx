import React, { useEffect, useState } from 'react';
import { ShieldCheck } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { ALLERGENS, ALLERGEN_DISCLAIMER, CITIES, DIETS } from '../lib/constants';
import type { CanonicalAllergen, Diet } from '../types/api';

export const ProfilePage: React.FC = () => {
  const { profile, updateProfile } = useAuth();

  const [name, setName] = useState(profile?.name ?? '');
  const [city, setCity] = useState(profile?.city ?? 'Bengaluru');
  const [addressText, setAddressText] = useState(profile?.address_text ?? '');
  const [diet, setDiet] = useState<Diet>(profile?.diet ?? 'veg');
  const [allergens, setAllergens] = useState<string[]>(profile?.allergens ?? []);
  const [defaultBudget, setDefaultBudget] = useState<string>(
    profile?.default_budget ? String(profile.default_budget) : '',
  );
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!profile) return;
    setName(profile.name);
    setCity(profile.city);
    setAddressText(profile.address_text);
    setDiet(profile.diet);
    setAllergens(profile.allergens);
    setDefaultBudget(profile.default_budget ? String(profile.default_budget) : '');
  }, [profile]);

  const toggleAllergen = (a: CanonicalAllergen) => {
    setAllergens((prev) => (prev.includes(a) ? prev.filter((x) => x !== a) : [...prev, a]));
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setMessage(null);
    setError(null);
    try {
      const trimmedBudget = defaultBudget.trim();
      const parsed = trimmedBudget ? Number(trimmedBudget) : null;
      if (parsed !== null && (!Number.isInteger(parsed) || parsed <= 0)) {
        throw new Error('Default budget must be a positive whole number in rupees.');
      }
      await updateProfile({
        name: name.trim(),
        city,
        address_text: addressText.trim(),
        diet,
        allergens,
        default_budget: parsed ?? undefined,
        clear_default_budget: parsed === null,
      });
      setMessage('Profile saved. Any pending order previews have been cleared for safety.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update profile.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="mx-auto max-w-2xl space-y-5 p-4 sm:p-6">
      <div>
        <h1 className="text-xl font-bold text-neutral-900">Profile &amp; Safety</h1>
        <p className="text-xs text-neutral-600">
          Your diet and allergen rules cannot be relaxed by Genie and are enforced on every search,
          cart update, and checkout.
        </p>
      </div>

      <form
        onSubmit={handleSave}
        className="space-y-4 rounded-xl border border-neutral-200 bg-white p-5"
      >
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label htmlFor="prof-name" className="block text-xs font-medium text-neutral-700">
              Full name
            </label>
            <input
              id="prof-name"
              type="text"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="mt-1 w-full rounded-lg border border-neutral-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="prof-email" className="block text-xs font-medium text-neutral-700">
              Email
            </label>
            <input
              id="prof-email"
              type="email"
              disabled
              value={profile?.email ?? ''}
              className="mt-1 w-full rounded-lg border border-neutral-200 bg-neutral-50 px-3 py-2 text-sm text-neutral-500"
            />
          </div>
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label htmlFor="prof-city" className="block text-xs font-medium text-neutral-700">
              City
            </label>
            <select
              id="prof-city"
              value={city}
              onChange={(e) => setCity(e.target.value)}
              className="mt-1 w-full rounded-lg border border-neutral-300 bg-white px-2.5 py-2 text-sm"
            >
              {CITIES.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="prof-budget" className="block text-xs font-medium text-neutral-700">
              Default budget preference (₹)
            </label>
            <input
              id="prof-budget"
              type="number"
              min={1}
              value={defaultBudget}
              onChange={(e) => setDefaultBudget(e.target.value)}
              placeholder="Optional"
              className="mt-1 w-full rounded-lg border border-neutral-300 px-3 py-2 text-sm"
            />
          </div>
        </div>

        <div className="rounded-lg border border-neutral-200 bg-neutral-50 px-3.5 py-2.5 text-xs text-neutral-600 space-y-1">
          <p>
            <strong className="text-neutral-800">Soft preference vs. hard budget:</strong> Your
            default budget is a soft preference — exceeding it triggers an acknowledgement step.
            When you ask Genie for food &ldquo;under ₹300&rdquo;, that becomes a strict hard budget
            unless you explicitly accept a proposed change.
          </p>
          <p>
            <strong className="text-neutral-800">Location estimates:</strong> When precise GPS
            coordinates are not provided, delivery distance and ETA are estimated from your
            selected city&apos;s center.
          </p>
        </div>

        <div>
          <label htmlFor="prof-address" className="block text-xs font-medium text-neutral-700">
            Delivery address
          </label>
          <textarea
            id="prof-address"
            rows={2}
            value={addressText}
            onChange={(e) => setAddressText(e.target.value)}
            placeholder="Street, area, landmark…"
            className="mt-1 w-full rounded-lg border border-neutral-300 px-3 py-2 text-sm"
          />
        </div>

        <div>
          <label htmlFor="prof-diet" className="block text-xs font-medium text-neutral-700">
            Dietary preference (non-relaxable)
          </label>
          <select
            id="prof-diet"
            value={diet}
            onChange={(e) => setDiet(e.target.value as Diet)}
            className="mt-1 w-full rounded-lg border border-neutral-300 bg-white px-2.5 py-2 text-sm"
          >
            {DIETS.map((d) => (
              <option key={d.value} value={d.value}>
                {d.label} — {d.description}
              </option>
            ))}
          </select>
        </div>

        <fieldset>
          <legend className="text-xs font-medium text-neutral-700">
            Excluded allergens (non-relaxable)
          </legend>
          <div className="mt-2 flex flex-wrap gap-2">
            {ALLERGENS.map((a) => {
              const active = allergens.includes(a.value);
              return (
                <button
                  key={a.value}
                  type="button"
                  aria-pressed={active}
                  onClick={() => toggleAllergen(a.value)}
                  className={`rounded-full border px-3.5 py-1.5 text-xs font-semibold transition-colors ${
                    active
                      ? 'border-[#EA580C] bg-[#EA580C] text-white shadow-sm'
                      : 'border-neutral-300 bg-white text-neutral-700 hover:border-neutral-400 hover:bg-neutral-50'
                  }`}
                >
                  {active ? `✓ ${a.label}` : a.label}
                </button>
              );
            })}
          </div>
        </fieldset>

        {error && (
          <div role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-800">
            {error}
          </div>
        )}
        {message && (
          <div className="rounded-lg border border-green-200 bg-green-50 px-3 py-2 text-xs text-green-800">
            {message}
          </div>
        )}

        <button
          type="submit"
          disabled={saving}
          className="rounded-lg bg-[#EA580C] px-4 py-2 text-sm font-semibold text-white hover:bg-[#C2410C] disabled:opacity-50"
        >
          {saving ? 'Saving…' : 'Save Profile'}
        </button>

        <p className="flex items-start gap-1.5 border-t border-neutral-100 pt-3 text-[11px] text-neutral-500">
          <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#EA580C]" />
          {ALLERGEN_DISCLAIMER}
        </p>
      </form>
    </div>
  );
};
