import React from 'react';
import { AlertTriangle, CheckCircle2, Minus, Plus, ShoppingBag, Trash2 } from 'lucide-react';
import type { CartResponse, OrderConfirmationResponse, PendingConsent } from '../types/api';
import { FoodImage } from './FoodImage';
import { SafetyPassport } from './SafetyPassport';

interface CartPanelProps {
  cart: CartResponse | null;
  preview: OrderConfirmationResponse | null;
  pendingConsent: PendingConsent | null;
  busy?: boolean;
  onUpdateQty: (dishId: string, quantity: number) => void;
  onRemove: (dishId: string) => void;
  onClear: () => void;
  onPreview: () => void;
  onApproveHighValue?: (confirmationId: string, approveHv: boolean, ackBudget: boolean) => void;
  onConfirmOrder?: (confirmationId: string) => void;
}

export const CartPanel: React.FC<CartPanelProps> = ({
  cart,
  preview,
  pendingConsent,
  busy = false,
  onUpdateQty,
  onRemove,
  onClear,
  onPreview,
  onApproveHighValue,
  onConfirmOrder,
}) => {
  const hasItems = Boolean(cart && cart.items.length > 0);
  const activeConfId = pendingConsent?.confirmation_id ?? preview?.confirmation_id ?? null;
  const approvalStage = pendingConsent?.approval_stage ?? preview?.approval_stage ?? 'STANDARD';
  const budgetOverrun = pendingConsent?.budget_overrun ?? preview?.budget_overrun ?? false;
  const budgetAcked = pendingConsent?.budget_warning_acked ?? preview?.budget_warning_acked ?? false;
  const needsHighValue = approvalStage === 'HIGH_VALUE_PENDING';
  const needsBudgetAck = budgetOverrun && !budgetAcked;

  return (
    <div className="space-y-3">
      <div className="rounded-xl border border-neutral-200 bg-white p-3.5">
        <div className="flex items-center justify-between border-b border-neutral-100 pb-2">
          <div className="flex items-center gap-1.5">
            <ShoppingBag className="h-4 w-4 text-[#EA580C]" aria-hidden="true" />
            <h3 className="text-sm font-semibold text-neutral-900">Your Cart</h3>
          </div>
          {hasItems && (
            <button
              type="button"
              disabled={busy}
              onClick={onClear}
              className="text-xs font-medium text-neutral-500 hover:text-red-700 disabled:opacity-50"
            >
              Clear
            </button>
          )}
        </div>

        {!hasItems ? (
          <p className="py-5 text-center text-xs text-neutral-500">
            Your cart is empty. Ask Genie or browse Explore Food to add safe dishes.
          </p>
        ) : (
          <>
            <p className="mt-2 text-xs text-neutral-600">
              <span className="font-semibold text-neutral-900">{cart?.restaurant_name}</span>
              {cart?.eta_minutes ? ` · ${cart.eta_minutes} min ETA` : ''}
            </p>
            <ul className="mt-2 divide-y divide-neutral-100">
              {cart?.items.map((item) => (
                <li key={item.dish_id} className="flex items-center justify-between gap-2 py-2 text-xs">
                  <FoodImage
                    dishName={item.dish_name}
                    vegType={item.veg_type}
                    jainFriendly={item.jain_friendly}
                    className="h-10 w-10 shrink-0"
                    thumbnail
                  />
                  <div className="min-w-0 flex-1">
                    <div className="truncate font-medium text-neutral-900">{item.dish_name}</div>
                    <div className="text-neutral-500">
                      ₹{item.unit_price} × {item.quantity} = ₹{item.line_total}
                    </div>
                  </div>
                  <div className="flex items-center gap-1 shrink-0">
                    <button
                      type="button"
                      disabled={busy}
                      aria-label={`Decrease quantity of ${item.dish_name}`}
                      onClick={() => onUpdateQty(item.dish_id, Math.max(0, item.quantity - 1))}
                      className="rounded border border-neutral-200 p-1 hover:bg-neutral-100 disabled:opacity-50"
                    >
                      <Minus className="h-3 w-3" />
                    </button>
                    <span className="w-5 text-center font-medium">{item.quantity}</span>
                    <button
                      type="button"
                      disabled={busy}
                      aria-label={`Increase quantity of ${item.dish_name}`}
                      onClick={() => onUpdateQty(item.dish_id, item.quantity + 1)}
                      className="rounded border border-neutral-200 p-1 hover:bg-neutral-100 disabled:opacity-50"
                    >
                      <Plus className="h-3 w-3" />
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      aria-label={`Remove ${item.dish_name}`}
                      onClick={() => onRemove(item.dish_id)}
                      className="ml-1 rounded p-1 text-neutral-400 hover:bg-red-50 hover:text-red-700 disabled:opacity-50"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </li>
              ))}
            </ul>

            <div className="mt-2 border-t border-neutral-100 pt-2.5 text-xs">
              <div className="flex justify-between font-semibold text-neutral-900">
                <span>Subtotal</span>
                <span>₹{cart?.subtotal}</span>
              </div>
              {cart?.budget_overrun && cart.default_budget && (
                <p className="mt-1.5 flex items-center gap-1 text-[11px] text-amber-800">
                  <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                  Exceeds default profile budget (₹{cart.default_budget})
                </p>
              )}
              {cart?.requires_high_value_approval && (
                <p className="mt-1 flex items-center gap-1 text-[11px] text-amber-800">
                  <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                  Above ₹2,000 — requires separate explicit approval
                </p>
              )}
            </div>

            <button
              type="button"
              disabled={busy || !cart?.is_safe}
              onClick={onPreview}
              className="mt-3 w-full rounded-lg bg-[#EA580C] px-3 py-2 text-xs font-semibold text-white hover:bg-[#C2410C] disabled:opacity-50"
            >
              Preview Order
            </button>
          </>
        )}
      </div>

      {activeConfId && (
        <div className="rounded-xl border border-orange-200 bg-orange-50/50 p-3.5 text-xs space-y-2.5">
          <div className="flex items-center justify-between">
            <h4 className="font-semibold text-neutral-900">Order Preview Ready</h4>
            <span className="font-mono text-[10px] text-neutral-500">
              {activeConfId.slice(0, 8)}…
            </span>
          </div>

          {preview?.safety_passport && <SafetyPassport passport={preview.safety_passport} compact />}

          {(needsHighValue || needsBudgetAck) && onApproveHighValue && (
            <div className="rounded-lg border border-amber-300 bg-amber-50 p-2.5 text-amber-950 space-y-2">
              <p className="font-semibold">Additional explicit approval required:</p>
              {needsHighValue && <p>• Order total exceeds ₹2,000 (high-value protection).</p>}
              {needsBudgetAck && <p>• Order exceeds your default profile budget.</p>}
              <button
                type="button"
                disabled={busy}
                onClick={() => onApproveHighValue(activeConfId, needsHighValue, needsBudgetAck)}
                className="w-full rounded-lg bg-amber-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-amber-800 disabled:opacity-50"
              >
                Approve &amp; Acknowledge
              </button>
            </div>
          )}

          {onConfirmOrder && !needsHighValue && !needsBudgetAck && (
            <button
              type="button"
              disabled={busy}
              onClick={() => onConfirmOrder(activeConfId)}
              className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-green-700 px-3 py-2 text-xs font-semibold text-white hover:bg-green-800 disabled:opacity-50"
            >
              <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
              Confirm &amp; Place Order
            </button>
          )}
        </div>
      )}
    </div>
  );
};
