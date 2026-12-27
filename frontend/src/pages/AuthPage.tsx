import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Eye, EyeOff, ShieldCheck, Sparkles, Wallet } from 'lucide-react';
import { BrandMark } from '../components/BrandMark';
import { useAuth } from '../context/AuthContext';
import { ALLERGENS, ALLERGEN_DISCLAIMER, CITIES, DIETS } from '../lib/constants';
import type { CanonicalAllergen, Diet } from '../types/api';

const HERO_IMAGES = [
  { src: '/images/optimized/dosa.webp', fallback: '/images/optimized/dosa.svg' },
  { src: '/images/optimized/veg-biryani.webp', fallback: '/images/optimized/veg-biryani.svg' },
  { src: '/images/optimized/paneer-curry.webp', fallback: '/images/optimized/paneer-curry.svg' },
  { src: '/images/optimized/veg-thali.webp', fallback: '/images/optimized/veg-thali.svg' },
] as const;

export const AuthPage: React.FC = () => {
  const { login, signup } = useAuth();
  const navigate = useNavigate();

  const [heroStage, setHeroStage] = useState<Record<string, 'photo' | 'illustration' | 'gradient'>>({});
  const [mode, setMode] = useState<'login' | 'signup'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [name, setName] = useState('');
  const [city, setCity] = useState<string>('Bengaluru');
  const [addressText, setAddressText] = useState('');
  const [diet, setDiet] = useState<Diet>('veg');
  const [allergens, setAllergens] = useState<CanonicalAllergen[]>([]);
  const [defaultBudget, setDefaultBudget] = useState<string>('500');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const toggleAllergen = (a: CanonicalAllergen) => {
    setAllergens((prev) => (prev.includes(a) ? prev.filter((x) => x !== a) : [...prev, a]));
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      if (mode === 'login') {
        await login(email.trim(), password);
      } else {
        const parsedBudget = defaultBudget.trim() ? Number(defaultBudget) : null;
        if (parsedBudget !== null && (!Number.isInteger(parsedBudget) || parsedBudget <= 0)) {
          throw new Error('Default budget must be a positive whole number in rupees.');
        }
        await signup({
          email: email.trim(),
          password,
          name: name.trim(),
          city,
          address_text: addressText.trim(),
          diet,
          allergens,
          default_budget: parsedBudget,
        });
      }
      navigate('/');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Authentication failed.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen bg-[#F7F7F5]">
      {/* Desktop Left Branded Panel */}
      <section className="relative hidden w-[48%] flex-col justify-between overflow-hidden bg-neutral-900 p-10 text-white lg:flex">
        <div className="absolute inset-0 grid grid-cols-2 grid-rows-2 opacity-40" aria-hidden="true">
          {HERO_IMAGES.map(({ src, fallback }) => {
            const st = heroStage[src] ?? 'photo';
            if (st === 'gradient') {
              return <div key={src} className="h-full w-full bg-gradient-to-br from-orange-950/70 to-neutral-900" />;
            }
            return (
              <img
                key={src}
                src={st === 'illustration' ? fallback : src}
                alt=""
                loading="eager"
                decoding="async"
                onError={() =>
                  setHeroStage((prev) => ({
                    ...prev,
                    [src]: st === 'photo' ? 'illustration' : 'gradient',
                  }))
                }
                className="h-full w-full object-cover"
              />
            );
          })}
        </div>
        <div className="absolute inset-0 bg-neutral-950/65" aria-hidden="true" />

        <div className="relative z-10 flex items-center gap-2.5">
          <BrandMark size={38} />
          <span className="text-xl font-bold tracking-tight">Twiggy Genie</span>
        </div>

        <div className="relative z-10 max-w-md space-y-6">
          <div className="space-y-3">
            <h1 className="text-4xl font-bold leading-tight tracking-tight">
              Your cravings.
              <br />
              <span className="text-[#FB923C]">Your rules.</span>
            </h1>
            <p className="text-sm leading-relaxed text-neutral-200">
              AI-powered food ordering that checks your diet, allergen exclusions, delivery time,
              and budget in code before every recommendation and checkout.
            </p>
          </div>

          <ul className="space-y-3.5 text-sm">
            <li className="flex items-start gap-3">
              <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[#EA580C]/90">
                <ShieldCheck className="h-4 w-4 text-white" aria-hidden="true" />
              </span>
              <div>
                <div className="font-semibold">Intelligent safety checks</div>
                <p className="text-xs text-neutral-300">
                  Non-relaxable diet and allergen guardrails backed by a transparent Safety Passport.
                </p>
              </div>
            </li>
            <li className="flex items-start gap-3">
              <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[#EA580C]/90">
                <Sparkles className="h-4 w-4 text-white" aria-hidden="true" />
              </span>
              <div>
                <div className="font-semibold">Personalized recommendations</div>
                <p className="text-xs text-neutral-300">
                  Explainable deterministic ranking tuned to your spice, cuisine, and speed preferences.
                </p>
              </div>
            </li>
            <li className="flex items-start gap-3">
              <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[#EA580C]/90">
                <Wallet className="h-4 w-4 text-white" aria-hidden="true" />
              </span>
              <div>
                <div className="font-semibold">Budget-aware ordering</div>
                <p className="text-xs text-neutral-300">
                  Hard spending limits, safe trade-off proposals, and two-stage approval over ₹2,000.
                </p>
              </div>
            </li>
          </ul>
        </div>

        <p className="relative z-10 text-[11px] text-neutral-400">
          Representative food photography shown for illustration — does not verify ingredients or allergen safety. {ALLERGEN_DISCLAIMER}
        </p>
      </section>

      {/* Auth Form Panel */}
      <main className="flex flex-1 items-center justify-center px-4 py-8 sm:px-8">
        <div className="w-full max-w-md rounded-2xl border border-neutral-200 bg-white p-6 shadow-[0_2px_12px_rgba(0,0,0,0.04)] sm:p-8">
          <div className="flex items-center gap-2.5 lg:hidden">
            <BrandMark size={34} />
            <div>
              <div className="text-lg font-bold text-neutral-900">Twiggy Genie</div>
              <div className="text-xs text-neutral-500">Your cravings. Your rules.</div>
            </div>
          </div>

          <div className="mt-4 lg:mt-0">
            <h2 className="text-xl font-bold text-neutral-900">
              {mode === 'login' ? 'Welcome back' : 'Create your account'}
            </h2>
            <p className="mt-1 text-xs text-neutral-500">
              {mode === 'login'
                ? 'Sign in to continue ordering with your safety preferences.'
                : 'Set your diet, allergens, and delivery city once.'}
            </p>
          </div>

          <div className="mt-5 flex rounded-xl bg-neutral-100 p-1 text-sm font-medium">
            <button
              type="button"
              onClick={() => {
                setMode('login');
                setError(null);
              }}
              className={`flex-1 rounded-lg py-2 transition-colors ${
                mode === 'login' ? 'bg-white text-neutral-900 shadow-sm' : 'text-neutral-600'
              }`}
            >
              Log in
            </button>
            <button
              type="button"
              onClick={() => {
                setMode('signup');
                setError(null);
              }}
              className={`flex-1 rounded-lg py-2 transition-colors ${
                mode === 'signup' ? 'bg-white text-neutral-900 shadow-sm' : 'text-neutral-600'
              }`}
            >
              Sign up
            </button>
          </div>

          <form onSubmit={handleSubmit} className="mt-5 space-y-3.5">
            {mode === 'signup' && (
              <div>
                <label htmlFor="auth-name" className="block text-xs font-medium text-neutral-700">
                  Full name
                </label>
                <input
                  id="auth-name"
                  type="text"
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-neutral-300 px-3 py-2 text-sm"
                  placeholder="Aarav Sharma"
                />
              </div>
            )}

            <div>
              <label htmlFor="auth-email" className="block text-xs font-medium text-neutral-700">
                Email
              </label>
              <input
                id="auth-email"
                type="email"
                required
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="mt-1 w-full rounded-lg border border-neutral-300 px-3 py-2 text-sm"
                placeholder="you@example.com"
              />
            </div>

            <div>
              <label htmlFor="auth-password" className="block text-xs font-medium text-neutral-700">
                Password
              </label>
              <div className="relative mt-1">
                <input
                  id="auth-password"
                  type={showPassword ? 'text' : 'password'}
                  required
                  minLength={mode === 'signup' ? 8 : 1}
                  autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="w-full rounded-lg border border-neutral-300 px-3 py-2 pr-10 text-sm"
                  placeholder={mode === 'signup' ? 'At least 8 characters' : 'Your password'}
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((v) => !v)}
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  aria-pressed={showPassword}
                  className="absolute inset-y-0 right-0 flex items-center px-3 text-neutral-500 hover:text-neutral-800"
                >
                  {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
            </div>

            {mode === 'signup' && (
              <>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label htmlFor="auth-city" className="block text-xs font-medium text-neutral-700">
                      City
                    </label>
                    <select
                      id="auth-city"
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
                    <label htmlFor="auth-budget" className="block text-xs font-medium text-neutral-700">
                      Default budget (₹)
                    </label>
                    <input
                      id="auth-budget"
                      type="number"
                      min={1}
                      value={defaultBudget}
                      onChange={(e) => setDefaultBudget(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-neutral-300 px-3 py-2 text-sm"
                      placeholder="Optional"
                    />
                  </div>
                </div>

                <div>
                  <label htmlFor="auth-address" className="block text-xs font-medium text-neutral-700">
                    Delivery address (optional)
                  </label>
                  <input
                    id="auth-address"
                    type="text"
                    value={addressText}
                    onChange={(e) => setAddressText(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-neutral-300 px-3 py-2 text-sm"
                    placeholder="City-center coordinates used if omitted"
                  />
                </div>

                <div>
                  <label htmlFor="auth-diet" className="block text-xs font-medium text-neutral-700">
                    Dietary preference
                  </label>
                  <select
                    id="auth-diet"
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
                  <legend className="text-xs font-medium text-neutral-700">Allergens to exclude</legend>
                  <div className="mt-1.5 flex flex-wrap gap-1.5">
                    {ALLERGENS.map((a) => {
                      const selected = allergens.includes(a.value);
                      return (
                        <button
                          key={a.value}
                          type="button"
                          onClick={() => toggleAllergen(a.value)}
                          aria-pressed={selected}
                          className={`rounded-full border px-2.5 py-1 text-xs font-medium transition-colors ${
                            selected
                              ? 'border-[#EA580C] bg-orange-50 text-[#EA580C]'
                              : 'border-neutral-200 bg-white text-neutral-600 hover:bg-neutral-50'
                          }`}
                        >
                          {a.label}
                        </button>
                      );
                    })}
                  </div>
                </fieldset>
              </>
            )}

            {error && (
              <div role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-800">
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={submitting}
              className="w-full rounded-lg bg-[#EA580C] px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-[#C2410C] disabled:opacity-50"
            >
              {submitting
                ? mode === 'login'
                  ? 'Signing in…'
                  : 'Creating account…'
                : mode === 'login'
                  ? 'Sign in'
                  : 'Create account'}
            </button>
          </form>

          <p className="mt-4 flex items-start gap-1.5 text-[11px] leading-relaxed text-neutral-500 lg:hidden">
            <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#EA580C]" aria-hidden="true" />
            {ALLERGEN_DISCLAIMER}
          </p>
        </div>
      </main>
    </div>
  );
};
