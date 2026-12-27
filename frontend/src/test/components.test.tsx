import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { CartPanel } from '../components/CartPanel';
import { RecommendationCard } from '../components/RecommendationCard';
import { SafeMarkdown } from '../components/SafeMarkdown';
import { SafetyPassport } from '../components/SafetyPassport';
import { TradeOffCard } from '../components/TradeOffCard';
import type {
  CartResponse,
  OrderConfirmationResponse,
  SafetyPassport as SafetyPassportData,
  TradeOffProposal,
} from '../types/api';

const basePassport: SafetyPassportData = {
  restaurant_id: 'R085',
  restaurant_name: 'Sweet Corner 85',
  dish_ids: ['D2114'],
  user_diet: 'veg',
  dish_diet_types: ['veg'],
  jain_friendly: false,
  excluded_allergens: ['peanut'],
  declared_allergens: [],
  allergen_status: 'satisfied',
  restaurant_open: true,
  city_compatible: 'satisfied',
  quantity: 1,
  unit_price: 272,
  total_price: 272,
  explicit_budget_limit: 300,
  remaining_budget: 28,
  default_profile_budget: 500,
  budget_overrun: false,
  estimated_eta_minutes: 19,
  requested_eta_limit: 30,
  eta_margin_minutes: 11,
  required_approvals: [],
  overall_status: 'satisfied',
  evaluation_scope: 'exact_match',
  relaxed_constraint: null,
  is_authorized_order: false,
  checks: [],
  allergen_disclaimer: 'Catalogue-listed allergens only; no cross-contamination guarantee.',
};

describe('SafetyPassport', () => {
  it('distinguishes exact-match recommendations from unaccepted trade-offs', () => {
    const { rerender } = render(<SafetyPassport passport={basePassport} />);
    expect(screen.getByText('Exact-Match Recommendation')).toBeInTheDocument();
    expect(screen.getByText(/not an authorized order/i)).toBeInTheDocument();

    rerender(
      <SafetyPassport
        passport={{
          ...basePassport,
          evaluation_scope: 'proposed_trade_off',
          relaxed_constraint: 'max_total_budget',
          overall_status: 'approval_required',
          required_approvals: ['trade_off_acceptance'],
        }}
      />,
    );
    expect(screen.getByText('Proposed Trade-Off (Not Accepted)')).toBeInTheDocument();
    expect(screen.getByText(/not your original constraints/i)).toBeInTheDocument();
  });
});

describe('TradeOffCard', () => {
  it('requires explicit user click to accept a trade-off proposal', () => {
    const onAccept = vi.fn();
    const proposal: TradeOffProposal = {
      relaxed_constraint: 'max_total_budget',
      original_value: 180,
      proposed_value: 272,
      delta_summary: '+₹92 total budget',
      requires_explicit_acceptance: true,
      is_proposal_only: true,
      explanation: 'No match within ₹180.',
      recommendation: {
        restaurant_id: 'R085',
        restaurant_name: 'Sweet Corner 85',
        city: 'Bengaluru',
        cuisine: 'South Indian',
        dish_id: 'D2114',
        dish_name: 'Mysore Masala Dosa',
        veg_type: 'veg',
        jain_friendly: false,
        spice_level: 4,
        allergens: [],
        dish_rating: 4.7,
        restaurant_rating: 4.5,
        quantity: 1,
        unit_price: 272,
        item_total_price: 272,
        projected_total_price: 272,
        prep_minutes: 12,
        travel_minutes: 7,
        eta_minutes: 19,
        score: 76.8,
        priority_mode: 'balanced',
        score_note: 'Deterministic score',
        component_scores: [],
        explanations: [],
        safety_passport: { ...basePassport, evaluation_scope: 'proposed_trade_off' },
      },
      safety_passport: { ...basePassport, evaluation_scope: 'proposed_trade_off' },
    };

    render(<TradeOffCard proposal={proposal} index={0} onAccept={onAccept} />);
    expect(onAccept).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: /accept alternative/i }));
    expect(onAccept).toHaveBeenCalledWith(0);
  });
});

describe('CartPanel high-value gating', () => {
  it('shows separate approval button and hides place order when HIGH_VALUE_PENDING', () => {
    const onApprove = vi.fn();
    const onConfirm = vi.fn();
    const cart: CartResponse = {
      cart_id: 'cart-1',
      version: 2,
      restaurant_id: 'R085',
      restaurant_name: 'Sweet Corner 85',
      restaurant_is_open: true,
      items: [
        {
          dish_id: 'D2114',
          dish_name: 'Mysore Masala Dosa',
          veg_type: 'veg',
          jain_friendly: false,
          spice_level: 4,
          allergens: [],
          unit_price: 272,
          prep_minutes: 12,
          quantity: 8,
          line_total: 2176,
          is_safe: true,
          safety_violations: [],
        },
      ],
      subtotal: 2176,
      distance_km: 2.1,
      eta_minutes: 19,
      requires_high_value_approval: true,
      budget_overrun: true,
      default_budget: 500,
      is_safe: true,
      safety_violations: [],
      allergen_disclaimer: basePassport.allergen_disclaimer,
    };
    const preview: OrderConfirmationResponse = {
      confirmation_id: '11111111-1111-1111-1111-111111111111',
      cart_version: 2,
      restaurant_id: 'R085',
      restaurant_name: 'Sweet Corner 85',
      items: cart.items,
      total_amount: 2176,
      eta_minutes: 19,
      max_budget: null,
      default_budget: 500,
      budget_overrun: true,
      budget_warning_acked: false,
      approval_stage: 'HIGH_VALUE_PENDING',
      requires_high_value_approval: true,
      requires_budget_overrun_approval: true,
      disclosure: [],
      expires_at: new Date(Date.now() + 300_000).toISOString(),
      allergen_disclaimer: basePassport.allergen_disclaimer,
      safety_passport: {
        ...basePassport,
        evaluation_scope: 'live_cart',
        total_price: 2176,
        quantity: 8,
        overall_status: 'approval_required',
        required_approvals: ['high_value_approval', 'budget_overrun_acknowledgement'],
      },
    };

    render(
      <CartPanel
        cart={cart}
        preview={preview}
        pendingConsent={null}
        onUpdateQty={vi.fn()}
        onRemove={vi.fn()}
        onClear={vi.fn()}
        onPreview={vi.fn()}
        onApproveHighValue={onApprove}
        onConfirmOrder={onConfirm}
      />,
    );

    expect(screen.queryByRole('button', { name: /confirm & place order/i })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /approve & acknowledge/i }));
    expect(onApprove).toHaveBeenCalledWith(preview.confirmation_id, true, true);
    expect(onConfirm).not.toHaveBeenCalled();
  });
});

describe('SafeMarkdown and RecommendationCard safety polish', () => {
  it('renders bold markdown safely while stripping raw HTML and unsafe javascript links', () => {
    render(
      <SafeMarkdown content={'**Masala Dosa** <script>alert(1)</script> [click](javascript:alert(2))'} />,
    );
    expect(screen.getByText('Masala Dosa').tagName).toBe('STRONG');
    expect(document.querySelector('script')).toBeNull();
    expect(document.querySelector('a[href^="javascript:"]')).toBeNull();
  });

  it('shows Not configured (never Passed) for unconfigured allergen exclusions', () => {
    render(
      <SafetyPassport
        passport={{
          ...basePassport,
          excluded_allergens: [],
          allergen_status: 'not_requested',
          checks: [
            {
              name: 'allergens',
              status: 'not_requested',
              summary: 'No allergen exclusions requested.',
              expected: null,
              actual: 'dairy',
            },
          ],
        }}
      />,
    );
    expect(screen.getByText('Not configured')).toBeInTheDocument();
    expect(screen.getByText(/no exclusions configured/i)).toBeInTheDocument();
  });

  it('marks other-restaurant recommendations as browse-only and disables Add', () => {
    const onAdd = vi.fn();
    render(
      <RecommendationCard
        recommendation={{
          restaurant_id: 'R109',
          restaurant_name: 'Urban Junction 109',
          city: 'Bengaluru',
          cuisine: 'South Indian',
          dish_id: 'D2707',
          dish_name: 'Pani Puri',
          veg_type: 'veg',
          jain_friendly: false,
          spice_level: 2,
          allergens: [],
          dish_rating: 4.3,
          restaurant_rating: 4.2,
          quantity: 1,
          unit_price: 92,
          item_total_price: 92,
          projected_total_price: 92,
          prep_minutes: 10,
          travel_minutes: 15,
          eta_minutes: 25,
          score: 81.4,
          priority_mode: 'balanced',
          score_note: 'Deterministic score',
          component_scores: [],
          explanations: [],
          safety_passport: basePassport,
        }}
        activeCartRestaurantId="R007"
        activeCartRestaurantName="Dosa Junction 7"
        onAdd={onAdd}
      />,
    );
    expect(screen.getByText(/browse only/i)).toBeInTheDocument();
    expect(screen.getByText('Match 81/100')).toBeInTheDocument();
    const btn = screen.getByRole('button', { name: /other restaurant/i });
    expect(btn).toBeDisabled();
    fireEvent.click(btn);
    expect(onAdd).not.toHaveBeenCalled();
  });
});
