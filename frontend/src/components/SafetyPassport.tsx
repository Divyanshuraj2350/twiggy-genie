import React, { useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  MinusCircle,
  ShieldAlert,
  ShieldCheck,
  XCircle,
} from 'lucide-react';
import type { PassportScope, PassportStatus, SafetyPassport as SafetyPassportData } from '../types/api';

interface SafetyPassportProps {
  passport: SafetyPassportData;
  compact?: boolean;
}

const SCOPE_META: Record<PassportScope, { label: string; className: string }> = {
  exact_match: {
    label: 'Exact-Match Recommendation',
    className: 'bg-green-50 text-green-800 border-green-200',
  },
  proposed_trade_off: {
    label: 'Proposed Trade-Off (Not Accepted)',
    className: 'bg-amber-50 text-amber-900 border-amber-300',
  },
  live_cart: {
    label: 'Live Cart Preview',
    className: 'bg-orange-50 text-orange-900 border-orange-200',
  },
};

function friendlyStatusLabel(status: PassportStatus, checkName?: string): string {
  if (status === 'satisfied') return 'Passed';
  if (status === 'violated') return 'Failed';
  if (status === 'approval_required') return 'Approval required';
  if (status === 'not_requested') {
    return checkName === 'allergens' ? 'Not configured' : 'Not requested';
  }
  return 'Unknown';
}

function StatusIcon({ status }: { status: PassportStatus }) {
  switch (status) {
    case 'satisfied':
      return <CheckCircle2 className="h-4 w-4 shrink-0 text-green-700" aria-hidden="true" />;
    case 'violated':
      return <XCircle className="h-4 w-4 shrink-0 text-red-700" aria-hidden="true" />;
    case 'approval_required':
      return <AlertTriangle className="h-4 w-4 shrink-0 text-amber-700" aria-hidden="true" />;
    default:
      return <MinusCircle className="h-4 w-4 shrink-0 text-neutral-400" aria-hidden="true" />;
  }
}

function statusPillClass(status: PassportStatus): string {
  if (status === 'satisfied') return 'bg-green-100 text-green-800';
  if (status === 'violated') return 'bg-red-100 text-red-800';
  if (status === 'approval_required') return 'bg-amber-100 text-amber-900';
  return 'bg-neutral-100 text-neutral-700';
}

export const SafetyPassport: React.FC<SafetyPassportProps> = ({ passport, compact = false }) => {
  const [expanded, setExpanded] = useState(!compact);
  const scopeMeta = SCOPE_META[passport.evaluation_scope] ?? SCOPE_META.exact_match;
  const isTradeOff = passport.evaluation_scope === 'proposed_trade_off';

  return (
    <section
      aria-label="Genie Safety Passport"
      className={`rounded-xl border bg-white ${
        isTradeOff
          ? 'border-amber-300'
          : passport.overall_status === 'violated'
            ? 'border-red-300'
            : 'border-neutral-200'
      } ${compact ? 'p-3' : 'p-4'}`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-neutral-100 pb-2">
        <div className="flex items-center gap-1.5">
          {passport.overall_status === 'violated' ? (
            <ShieldAlert className="h-4 w-4 text-red-700" aria-hidden="true" />
          ) : (
            <ShieldCheck className="h-4 w-4 text-[#EA580C]" aria-hidden="true" />
          )}
          <h3 className="text-sm font-semibold text-neutral-900">Safety Passport</h3>
        </div>
        <span
          className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${statusPillClass(passport.overall_status)}`}
        >
          {friendlyStatusLabel(passport.overall_status)}
        </span>
      </div>

      <div className="mt-2 flex flex-wrap items-center gap-1.5">
        <span className={`rounded-full border px-2 py-0.5 text-[10px] font-medium ${scopeMeta.className}`}>
          {scopeMeta.label}
        </span>
        <span className="text-[11px] text-neutral-600 truncate">
          {passport.restaurant_name} · {passport.dish_ids.length} dish
          {passport.dish_ids.length === 1 ? '' : 'es'}
        </span>
      </div>

      {isTradeOff && (
        <div className="mt-2 rounded-lg border border-amber-200 bg-amber-50 px-2.5 py-2 text-xs text-amber-900">
          Evaluated against proposed relaxed constraint{' '}
          <strong className="font-semibold">
            {(passport.relaxed_constraint ?? 'constraint').replace(/_/g, ' ')}
          </strong>
          , not your original constraints. This is not an exact match or an authorized order.
        </div>
      )}

      {!passport.is_authorized_order && (
        <p className="mt-1.5 text-[11px] text-neutral-500">
          Read-only safety summary — not an authorized order.
        </p>
      )}

      <dl className="mt-2.5 grid grid-cols-2 gap-x-3 gap-y-2 text-xs">
        <div>
          <dt className="text-neutral-500">Dietary rule</dt>
          <dd className="font-medium capitalize text-neutral-900">
            {passport.user_diet}
            {passport.jain_friendly ? ' (Jain)' : ''}
          </dd>
        </div>
        <div>
          <dt className="text-neutral-500">Restaurant</dt>
          <dd className="font-medium text-neutral-900">
            {passport.restaurant_open ? 'Open now' : 'Closed'}
          </dd>
        </div>
        <div>
          <dt className="text-neutral-500">Total / Qty</dt>
          <dd className="font-medium text-neutral-900">
            ₹{passport.total_price} ({passport.quantity} item{passport.quantity === 1 ? '' : 's'})
          </dd>
        </div>
        <div>
          <dt className="text-neutral-500">Delivery ETA</dt>
          <dd className="font-medium text-neutral-900">
            {passport.estimated_eta_minutes} min
            {passport.requested_eta_limit !== null ? ` / ≤ ${passport.requested_eta_limit}` : ''}
          </dd>
        </div>
        <div className="col-span-2">
          <dt className="text-neutral-500">Allergens</dt>
          <dd className="font-medium text-neutral-900">
            {passport.excluded_allergens.length > 0
              ? `Exclusions: ${passport.excluded_allergens.join(', ')}`
              : 'No exclusions configured'}
            {' · '}
            <span className="text-neutral-700">
              Declared:{' '}
              {passport.declared_allergens.length > 0
                ? passport.declared_allergens.join(', ')
                : 'none listed'}
            </span>
          </dd>
        </div>
      </dl>

      {passport.required_approvals.length > 0 && (
        <div className="mt-2.5 rounded-lg border border-amber-200 bg-amber-50 px-2.5 py-2 text-xs text-amber-900">
          <span className="font-semibold">Action needed:</span>{' '}
          {passport.required_approvals.map((a) => a.replace(/_/g, ' ')).join(', ')}
        </div>
      )}

      {passport.checks.length > 0 && (
        <div className="mt-2.5 border-t border-neutral-100 pt-2">
          <button
            type="button"
            onClick={() => setExpanded((v) => !v)}
            aria-expanded={expanded}
            className="flex items-center gap-1 text-[11px] font-medium text-neutral-600 hover:text-neutral-900"
          >
            {expanded ? (
              <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
            ) : (
              <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            {expanded ? 'Hide detailed checks' : `View ${passport.checks.length} detailed checks`}
          </button>
          {expanded && (
            <ul className="mt-2 space-y-1.5">
              {passport.checks.map((chk, idx) => (
                <li key={`${chk.name}-${idx}`} className="flex items-start gap-2 text-xs">
                  <StatusIcon status={chk.status} />
                  <div className="min-w-0 flex-1">
                    <span className="font-medium capitalize text-neutral-800">
                      {chk.name.replace(/_/g, ' ')}
                    </span>{' '}
                    <span className="rounded bg-neutral-100 px-1 py-0.5 text-[10px] font-medium text-neutral-600">
                      {friendlyStatusLabel(chk.status, chk.name)}
                    </span>
                    <p className="text-[11px] text-neutral-600">{chk.summary}</p>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      <p className="mt-2.5 border-t border-neutral-100 pt-2 text-[11px] leading-relaxed text-neutral-500">
        {passport.allergen_disclaimer}
      </p>
    </section>
  );
};
