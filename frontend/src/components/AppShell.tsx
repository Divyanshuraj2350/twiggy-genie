import React, { useState } from 'react';
import { NavLink, Outlet } from 'react-router-dom';
import {
  BarChart3,
  Compass,
  Heart,
  LogOut,
  MapPin,
  Menu,
  MessageSquare,
  Package,
  Shield,
  ShoppingBag,
  X,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { useCart } from '../context/CartContext';
import { BrandMark } from './BrandMark';

const NAV_ITEMS = [
  { to: '/', label: 'Genie Chat', icon: MessageSquare },
  { to: '/explore', label: 'Explore Food', icon: Compass },
  { to: '/orders', label: 'My Orders', icon: Package },
  { to: '/preferences', label: 'My Preferences', icon: Heart },
  { to: '/profile', label: 'Profile & Safety', icon: Shield },
  { to: '/evaluations', label: 'Evaluation Center', icon: BarChart3 },
];

export const AppShell: React.FC = () => {
  const { profile, logout } = useAuth();
  const { cart } = useCart();
  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  const itemCount = cart?.items.reduce((sum, item) => sum + item.quantity, 0) ?? 0;

  return (
    <div className="flex min-h-screen flex-col bg-[#F7F7F5] text-neutral-900">
      {/* Top Navigation */}
      <header className="sticky top-0 z-30 flex h-14 items-center justify-between border-b border-neutral-200 bg-white px-4">
        <div className="flex items-center gap-3">
          <button
            type="button"
            className="rounded-lg p-1.5 text-neutral-600 hover:bg-neutral-100 lg:hidden"
            aria-label="Toggle navigation menu"
            onClick={() => setMobileNavOpen((v) => !v)}
          >
            {mobileNavOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
          </button>
          <div className="flex items-center gap-2">
            <BrandMark size={30} />
            <span className="text-base font-bold tracking-tight text-neutral-900">
              Twiggy Genie
            </span>
          </div>
          {profile && (
            <span className="hidden items-center gap-1 rounded-full bg-neutral-100 px-2.5 py-1 text-xs font-medium text-neutral-700 sm:inline-flex">
              <MapPin className="h-3.5 w-3.5 text-[#EA580C]" aria-hidden="true" />
              {profile.city}
            </span>
          )}
        </div>

        <div className="flex items-center gap-2 sm:gap-3">
          {profile && (
            <div className="hidden items-center gap-2 text-xs sm:flex">
              <span className="rounded-full border border-green-200 bg-green-50 px-2 py-0.5 font-medium capitalize text-green-800">
                {profile.diet}
              </span>
              {profile.allergens.length > 0 && (
                <span className="rounded-full border border-amber-200 bg-amber-50 px-2 py-0.5 font-medium text-amber-900">
                  No {profile.allergens.join(', ')}
                </span>
              )}
            </div>
          )}
          <span
            className="inline-flex items-center gap-1 rounded-full bg-orange-50 px-2.5 py-1 text-xs font-semibold text-[#EA580C]"
            aria-label={`${itemCount} items in cart`}
          >
            <ShoppingBag className="h-3.5 w-3.5" aria-hidden="true" />
            {itemCount}
          </span>
          <button
            type="button"
            onClick={logout}
            className="inline-flex items-center gap-1 rounded-lg border border-neutral-200 px-2.5 py-1.5 text-xs font-medium text-neutral-700 hover:bg-neutral-50"
          >
            <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
            <span className="hidden sm:inline">Log out</span>
          </button>
        </div>
      </header>

      <div className="flex min-h-0 flex-1">
        {/* Single Desktop Navigation Sidebar (merges cleanly on non-chat routes; Genie Chat embeds history in this slot) */}
        <aside className="hidden w-52 shrink-0 flex-col justify-between border-r border-neutral-200 bg-white p-3 lg:flex">
          <nav aria-label="Main navigation" className="space-y-1">
            {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
              <NavLink
                key={to}
                to={to}
                end={to === '/'}
                className={({ isActive }) =>
                  `flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
                    isActive
                      ? 'bg-orange-50 text-[#EA580C]'
                      : 'text-neutral-700 hover:bg-neutral-100'
                  }`
                }
              >
                <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span>{label}</span>
              </NavLink>
            ))}
          </nav>
          {profile && (
            <div className="mt-6 rounded-xl border border-neutral-200 bg-neutral-50 p-3 text-xs">
              <div className="truncate font-semibold text-neutral-900">{profile.name}</div>
              <div className="truncate text-neutral-500">{profile.email}</div>
              <div className="mt-2 text-neutral-600">
                Default budget:{' '}
                <span className="font-medium text-neutral-900">
                  {profile.default_budget ? `₹${profile.default_budget}` : 'Not set'}
                </span>
              </div>
            </div>
          )}
        </aside>

        {/* Mobile Nav Drawer */}
        {mobileNavOpen && (
          <div className="fixed inset-0 z-40 flex lg:hidden">
            <div
              className="fixed inset-0 bg-black/30"
              onClick={() => setMobileNavOpen(false)}
              aria-hidden="true"
            />
            <nav
              aria-label="Mobile navigation"
              className="relative z-50 w-64 space-y-1 bg-white p-4 shadow-lg"
            >
              <div className="mb-3 flex items-center justify-between border-b border-neutral-100 pb-2">
                <div className="flex items-center gap-2">
                  <BrandMark size={26} />
                  <span className="font-bold text-neutral-900">Twiggy Genie</span>
                </div>
                <button
                  type="button"
                  onClick={() => setMobileNavOpen(false)}
                  aria-label="Close navigation"
                  className="rounded p-1 hover:bg-neutral-100"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
              {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
                <NavLink
                  key={to}
                  to={to}
                  end={to === '/'}
                  onClick={() => setMobileNavOpen(false)}
                  className={({ isActive }) =>
                    `flex items-center gap-2.5 rounded-lg px-3 py-2.5 text-sm font-medium ${
                      isActive ? 'bg-orange-50 text-[#EA580C]' : 'text-neutral-700 hover:bg-neutral-100'
                    }`
                  }
                >
                  <Icon className="h-4 w-4" aria-hidden="true" />
                  <span>{label}</span>
                </NavLink>
              ))}
            </nav>
          </div>
        )}

        {/* Main Content */}
        <main className="min-w-0 flex-1">
          <Outlet />
        </main>
      </div>
    </div>
  );
};
