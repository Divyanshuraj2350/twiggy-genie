import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { api } from '../lib/api';
import type { CartResponse } from '../types/api';
import { useAuth } from './AuthContext';

interface CartContextValue {
  cart: CartResponse | null;
  loading: boolean;
  error: string | null;
  refreshCart: () => Promise<CartResponse | null>;
  addItem: (dishId: string, quantity?: number) => Promise<CartResponse>;
  updateQty: (dishId: string, quantity: number) => Promise<CartResponse>;
  removeItem: (dishId: string) => Promise<CartResponse>;
  clearAll: () => Promise<CartResponse>;
  clearError: () => void;
}

const CartContext = createContext<CartContextValue | null>(null);

export const CartProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { token } = useAuth();
  const [cart, setCart] = useState<CartResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refreshCart = useCallback(async () => {
    if (!token) {
      setCart(null);
      return null;
    }
    setLoading(true);
    try {
      const data = await api.getCart(token);
      setCart(data);
      setError(null);
      return data;
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load cart.');
      return null;
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void refreshCart();
  }, [refreshCart]);

  const addItem = useCallback(
    async (dishId: string, quantity = 1) => {
      if (!token) throw new Error('Not authenticated.');
      const updated = await api.addToCart(token, dishId, quantity);
      setCart(updated);
      setError(null);
      return updated;
    },
    [token],
  );

  const updateQty = useCallback(
    async (dishId: string, quantity: number) => {
      if (!token) throw new Error('Not authenticated.');
      const updated = await api.updateCartItem(token, dishId, quantity);
      setCart(updated);
      setError(null);
      return updated;
    },
    [token],
  );

  const removeItem = useCallback(
    async (dishId: string) => {
      if (!token) throw new Error('Not authenticated.');
      const updated = await api.removeCartItem(token, dishId);
      setCart(updated);
      setError(null);
      return updated;
    },
    [token],
  );

  const clearAll = useCallback(async () => {
    if (!token) throw new Error('Not authenticated.');
    const updated = await api.clearCart(token);
    setCart(updated);
    setError(null);
    return updated;
  }, [token]);

  return (
    <CartContext.Provider
      value={{
        cart,
        loading,
        error,
        refreshCart,
        addItem,
        updateQty,
        removeItem,
        clearAll,
        clearError: () => setError(null),
      }}
    >
      {children}
    </CartContext.Provider>
  );
};

export function useCart(): CartContextValue {
  const ctx = useContext(CartContext);
  if (!ctx) throw new Error('useCart must be used inside CartProvider');
  return ctx;
}
