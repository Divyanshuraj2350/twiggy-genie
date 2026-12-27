import type {
  AuthResponse,
  CartResponse,
  GenieConversationDetail,
  GenieConversationSummary,
  OrderConfirmationResponse,
  OrderListResponse,
  OrderResponse,
  PreferenceMemorySummary,
  PriorityMode,
  ProfileResponse,
  ProfileUpdateRequest,
  RestaurantMenuResponse,
  RestaurantSearchResponse,
  SignupRequest,
} from '../types/api';

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/+$/, '') || '';

export function buildApiUrl(path: string): string {
  return `${API_BASE}${path.startsWith('/') ? path : `/${path}`}`;
}

export class ApiError extends Error {
  status: number;
  code: string;
  details?: Record<string, unknown>;

  constructor(message: string, status: number, code = 'API_ERROR', details?: Record<string, unknown>) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

let unauthorizedHandler: (() => void) | null = null;
export function setUnauthorizedHandler(fn: (() => void) | null) {
  unauthorizedHandler = fn;
}

async function request<T>(
  path: string,
  options: {
    method?: string;
    token?: string | null;
    body?: unknown;
    signal?: AbortSignal;
  } = {},
): Promise<T> {
  const headers: Record<string, string> = {};
  if (options.token) {
    headers.Authorization = `Bearer ${options.token}`;
  }
  if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }

  let res: Response;
  try {
    res = await fetch(buildApiUrl(path), {
      method: options.method ?? 'GET',
      headers,
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
      signal: options.signal,
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw err;
    }
    throw new ApiError('Unable to reach Twiggy Genie backend. Please check if the server is running.', 0, 'NETWORK_ERROR');
  }

  if (res.status === 401 && options.token) {
    unauthorizedHandler?.();
    throw new ApiError('Your session has expired. Please log in again.', 401, 'UNAUTHORIZED');
  }

  if (res.status === 204) {
    return undefined as T;
  }

  if (!res.ok) {
    let code = 'HTTP_ERROR';
    let message = `Request failed (${res.status}).`;
    let details: Record<string, unknown> | undefined;
    try {
      const json = (await res.json()) as {
        error?: { code?: string; message?: string; details?: Record<string, unknown> };
        detail?: string | Array<{ msg?: string }>;
      };
      if (json.error) {
        code = json.error.code || code;
        message = json.error.message || message;
        details = json.error.details;
      } else if (typeof json.detail === 'string') {
        message = json.detail;
      } else if (Array.isArray(json.detail) && json.detail.length > 0) {
        message = json.detail.map((d) => d.msg).filter(Boolean).join('; ') || message;
      }
    } catch {
      // Non-JSON error body
    }
    throw new ApiError(message, res.status, code, details);
  }

  return (await res.json()) as T;
}

export const api = {
  signup(payload: SignupRequest) {
    return request<AuthResponse>('/api/auth/signup', { method: 'POST', body: payload });
  },
  login(email: string, password: string) {
    return request<AuthResponse>('/api/auth/login', { method: 'POST', body: { email, password } });
  },
  getProfile(token: string) {
    return request<ProfileResponse>('/api/profile', { token });
  },
  updateProfile(token: string, payload: ProfileUpdateRequest) {
    return request<ProfileResponse>('/api/profile', { method: 'PUT', token, body: payload });
  },
  searchRestaurants(
    token: string,
    params: {
      city?: string;
      cuisine?: string;
      query?: string;
      open_only?: boolean;
      max_total_budget?: number;
      max_eta?: number;
      min_rating?: number;
      min_spice?: number;
      max_spice?: number;
      diet?: string;
      exclude_allergens?: string[];
      quantity?: number;
      priority?: PriorityMode;
      top_k?: number;
      respect_existing_cart?: boolean;
    },
  ) {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v === undefined || v === null || v === '') return;
      if (Array.isArray(v)) {
        v.forEach((item) => qs.append(k, String(item)));
      } else {
        qs.set(k, String(v));
      }
    });
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return request<RestaurantSearchResponse>(`/api/restaurants${suffix}`, { token });
  },
  getMenu(token: string, restaurantId: string, safeOnly = false) {
    return request<RestaurantMenuResponse>(
      `/api/restaurants/${encodeURIComponent(restaurantId)}/menu?safe_only=${safeOnly}`,
      { token },
    );
  },
  getCart(token: string) {
    return request<CartResponse>('/api/cart', { token });
  },
  addToCart(token: string, dishId: string, quantity = 1) {
    return request<CartResponse>('/api/cart/items', {
      method: 'POST',
      token,
      body: { dish_id: dishId, quantity },
    });
  },
  updateCartItem(token: string, dishId: string, quantity: number) {
    return request<CartResponse>(`/api/cart/items/${encodeURIComponent(dishId)}`, {
      method: 'PATCH',
      token,
      body: { quantity },
    });
  },
  removeCartItem(token: string, dishId: string) {
    return request<CartResponse>(`/api/cart/items/${encodeURIComponent(dishId)}`, {
      method: 'DELETE',
      token,
    });
  },
  swapCartItem(token: string, oldDishId: string, newDishId: string, quantity?: number) {
    return request<CartResponse>('/api/cart/swap', {
      method: 'POST',
      token,
      body: { old_dish_id: oldDishId, new_dish_id: newDishId, quantity },
    });
  },
  clearCart(token: string) {
    return request<CartResponse>('/api/cart', { method: 'DELETE', token });
  },
  previewOrder(token: string, maxBudget?: number | null) {
    return request<OrderConfirmationResponse>('/api/orders/preview', {
      method: 'POST',
      token,
      body: { max_budget: maxBudget ?? null, acknowledge_budget_overrun: false },
    });
  },
  approveOrderConfirmation(
    token: string,
    confirmationId: string,
    payload: { approve_high_value: boolean; acknowledge_budget_overrun: boolean },
  ) {
    return request<OrderConfirmationResponse>(
      `/api/orders/confirmations/${encodeURIComponent(confirmationId)}/approve`,
      { method: 'POST', token, body: payload },
    );
  },
  placeOrder(token: string, confirmationId: string) {
    return request<OrderResponse>('/api/orders/place', {
      method: 'POST',
      token,
      body: { confirmation_id: confirmationId },
    });
  },
  listOrders(token: string) {
    return request<OrderListResponse>('/api/orders', { token });
  },
  getOrder(token: string, orderId: string) {
    return request<OrderResponse>(`/api/orders/${encodeURIComponent(orderId)}`, { token });
  },
  cancelOrder(token: string, orderId: string) {
    return request<OrderResponse>(`/api/orders/${encodeURIComponent(orderId)}/cancel`, {
      method: 'POST',
      token,
    });
  },
  getPreferences(token: string) {
    return request<PreferenceMemorySummary>('/api/genie/preferences', { token });
  },
  createConversation(token: string, title?: string) {
    return request<GenieConversationDetail>('/api/genie/conversations', {
      method: 'POST',
      token,
      body: { title: title ?? null },
    });
  },
  listConversations(token: string) {
    return request<GenieConversationSummary[]>('/api/genie/conversations', { token });
  },
  getConversation(token: string, conversationId: string) {
    return request<GenieConversationDetail>(
      `/api/genie/conversations/${encodeURIComponent(conversationId)}`,
      { token },
    );
  },
  deleteConversation(token: string, conversationId: string) {
    return request<void>(`/api/genie/conversations/${encodeURIComponent(conversationId)}`, {
      method: 'DELETE',
      token,
    });
  },
  approveConversationConfirmation(
    token: string,
    conversationId: string,
    payload: {
      confirmation_id: string;
      approve_high_value: boolean;
      acknowledge_budget_overrun: boolean;
    },
  ) {
    return request(`/api/genie/conversations/${encodeURIComponent(conversationId)}/approve`, {
      method: 'POST',
      token,
      body: payload,
    });
  },
  confirmConversationOrder(token: string, conversationId: string, confirmationId: string) {
    return request<{ order: OrderResponse }>(
      `/api/genie/conversations/${encodeURIComponent(conversationId)}/confirm`,
      { method: 'POST', token, body: { confirmation_id: confirmationId } },
    );
  },
  acceptTradeOff(token: string, conversationId: string, proposalIndex: number) {
    return request(
      `/api/genie/conversations/${encodeURIComponent(conversationId)}/trade-off/accept`,
      { method: 'POST', token, body: { proposal_index: proposalIndex } },
    );
  },
};
