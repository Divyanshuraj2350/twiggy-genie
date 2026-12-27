import React, { useCallback, useEffect, useState } from 'react';
import { RefreshCw, XCircle } from 'lucide-react';
import { OrderTimeline } from '../components/OrderTimeline';
import { useAuth } from '../context/AuthContext';
import { api, buildApiUrl } from '../lib/api';
import { streamSseRequest } from '../lib/sse';
import type { OrderResponse } from '../types/api';

const TERMINAL = new Set(['DELIVERED', 'CANCELLED']);

export const OrdersPage: React.FC = () => {
  const { token, logout } = useAuth();
  const [orders, setOrders] = useState<OrderResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [trackingOrderId, setTrackingOrderId] = useState<string | null>(null);

  const loadOrders = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    try {
      const res = await api.listOrders(token);
      setOrders(res.orders);
      setError(null);
      const active = res.orders.find((o) => !TERMINAL.has(o.status));
      if (active) setTrackingOrderId(active.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load orders.');
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void loadOrders();
  }, [loadOrders]);

  useEffect(() => {
    if (!token || !trackingOrderId) return;
    const current = orders.find((o) => o.id === trackingOrderId);
    if (current && TERMINAL.has(current.status)) return;

    const controller = new AbortController();
    void streamSseRequest(buildApiUrl(`/api/orders/${trackingOrderId}/stream`), {
      method: 'GET',
      token,
      signal: controller.signal,
      onUnauthorized: logout,
      onEvent: (eventName, payload) => {
        if (eventName === 'order_status' && payload && typeof payload === 'object') {
          const updated = payload as OrderResponse;
          setOrders((prev) => prev.map((o) => (o.id === updated.id ? updated : o)));
        }
      },
    }).catch(() => {
      // Disconnected or aborted; user can manually refresh
    });

    return () => controller.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token, trackingOrderId]);

  const handleCancel = async (orderId: string) => {
    if (!token || !window.confirm('Cancel this order?')) return;
    setError(null);
    try {
      const updated = await api.cancelOrder(token, orderId);
      setOrders((prev) => prev.map((o) => (o.id === updated.id ? updated : o)));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Order cannot be cancelled.');
    }
  };

  return (
    <div className="mx-auto max-w-4xl space-y-5 p-4 sm:p-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-bold text-neutral-900">My Orders</h1>
          <p className="text-xs text-neutral-600">
            Live status streamed from the server&apos;s restart-safe lifecycle endpoint.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadOrders()}
          className="inline-flex items-center gap-1.5 rounded-lg border border-neutral-200 bg-white px-3 py-1.5 text-xs font-medium text-neutral-700 hover:bg-neutral-50"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh
        </button>
      </div>

      {error && (
        <div role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-800">
          {error}
        </div>
      )}

      {loading ? (
        <p className="text-xs text-neutral-500">Loading orders…</p>
      ) : orders.length === 0 ? (
        <div className="rounded-xl border border-neutral-200 bg-white p-8 text-center text-xs text-neutral-500">
          No orders yet. Place your first safe order with Genie Chat or Explore Food.
        </div>
      ) : (
        <div className="space-y-4">
          {orders.map((order) => (
            <article
              key={order.id}
              className="rounded-xl border border-neutral-200 bg-white p-4 space-y-3"
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <h2 className="text-sm font-bold text-neutral-900">{order.restaurant_name}</h2>
                  <p className="font-mono text-[11px] text-neutral-500">{order.id}</p>
                </div>
                <div className="text-right">
                  <div className="text-sm font-bold text-neutral-900">₹{order.total_amount}</div>
                  <div className="text-[11px] text-neutral-500">ETA {order.eta_minutes} min</div>
                </div>
              </div>

              <OrderTimeline status={order.status} />

              <ul className="space-y-1 border-t border-neutral-100 pt-2 text-xs text-neutral-700">
                {order.items.map((item) => (
                  <li key={item.dish_id} className="flex justify-between">
                    <span>
                      {item.quantity}× {item.dish_name}
                    </span>
                    <span>₹{item.line_total}</span>
                  </li>
                ))}
              </ul>

              <div className="flex flex-wrap items-center gap-2 pt-1">
                {!TERMINAL.has(order.status) && trackingOrderId !== order.id && (
                  <button
                    type="button"
                    onClick={() => setTrackingOrderId(order.id)}
                    className="rounded-lg border border-orange-200 bg-orange-50 px-3 py-1.5 text-xs font-medium text-[#EA580C]"
                  >
                    Track Live
                  </button>
                )}
                {order.cancellable && (
                  <button
                    type="button"
                    onClick={() => void handleCancel(order.id)}
                    className="inline-flex items-center gap-1 rounded-lg border border-red-200 bg-red-50 px-3 py-1.5 text-xs font-medium text-red-800 hover:bg-red-100"
                  >
                    <XCircle className="h-3.5 w-3.5" />
                    Cancel Order
                  </button>
                )}
              </div>
            </article>
          ))}
        </div>
      )}
    </div>
  );
};
