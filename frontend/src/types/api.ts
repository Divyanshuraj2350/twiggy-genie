export type Diet = 'veg' | 'jain' | 'eggetarian' | 'nonveg';
export type CanonicalAllergen =
  | 'dairy'
  | 'egg'
  | 'gluten'
  | 'peanut'
  | 'shellfish'
  | 'soy'
  | 'tree_nut';

export type PriorityMode = 'balanced' | 'cheapest' | 'fastest' | 'highest_rated';
export type PassportStatus =
  | 'satisfied'
  | 'violated'
  | 'not_requested'
  | 'unknown'
  | 'approval_required';
export type PassportScope = 'exact_match' | 'proposed_trade_off' | 'live_cart';

export type OrderLifecycleStatus =
  | 'PLACED'
  | 'ACCEPTED'
  | 'PREPARING'
  | 'OUT_FOR_DELIVERY'
  | 'DELIVERED'
  | 'CANCELLED';

export interface ProfileResponse {
  user_id: string;
  email: string;
  name: string;
  city: string;
  address_text: string;
  lat: number;
  lng: number;
  diet: Diet;
  allergens: string[];
  default_budget: number | null;
  updated_at: string;
}

export interface AuthResponse {
  token: string;
  token_type: string;
  user_id: string;
  profile: ProfileResponse;
}

export interface SignupRequest {
  email: string;
  password: string;
  name: string;
  city: string;
  address_text?: string;
  lat?: number | null;
  lng?: number | null;
  diet: Diet;
  allergens: string[];
  default_budget?: number | null;
}

export interface ProfileUpdateRequest {
  name?: string;
  city?: string;
  address_text?: string;
  lat?: number | null;
  lng?: number | null;
  diet?: Diet;
  allergens?: string[];
  default_budget?: number | null;
  clear_default_budget?: boolean;
}

export interface PassportCheck {
  name: string;
  status: PassportStatus;
  summary: string;
  expected: string | null;
  actual: string | null;
}

export interface SafetyPassport {
  restaurant_id: string;
  restaurant_name: string;
  dish_ids: string[];
  user_diet: string;
  dish_diet_types: string[];
  jain_friendly: boolean;
  excluded_allergens: string[];
  declared_allergens: string[];
  allergen_status: PassportStatus;
  restaurant_open: boolean;
  city_compatible: PassportStatus;
  quantity: number;
  unit_price: number | null;
  total_price: number;
  explicit_budget_limit: number | null;
  remaining_budget: number | null;
  default_profile_budget: number | null;
  budget_overrun: boolean;
  estimated_eta_minutes: number;
  requested_eta_limit: number | null;
  eta_margin_minutes: number | null;
  required_approvals: string[];
  overall_status: PassportStatus;
  evaluation_scope: PassportScope;
  relaxed_constraint: string | null;
  is_authorized_order: boolean;
  checks: PassportCheck[];
  allergen_disclaimer: string;
}

export interface ComponentScore {
  name: string;
  raw_score: number;
  effective_weight: number;
  weighted_contribution: number;
  explanation: string;
}

export interface RankedDishRecommendation {
  restaurant_id: string;
  restaurant_name: string;
  city: string;
  cuisine: string;
  dish_id: string;
  dish_name: string;
  veg_type: string;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  dish_rating: number;
  restaurant_rating: number;
  quantity: number;
  unit_price: number;
  item_total_price: number;
  projected_total_price: number;
  prep_minutes: number;
  travel_minutes: number;
  eta_minutes: number;
  score: number;
  priority_mode: PriorityMode;
  score_note: string;
  component_scores: ComponentScore[];
  explanations: string[];
  safety_passport: SafetyPassport;
}

export interface TradeOffProposal {
  relaxed_constraint: string;
  original_value: unknown;
  proposed_value: unknown;
  delta_summary: string;
  requires_explicit_acceptance: boolean;
  is_proposal_only: boolean;
  explanation: string;
  recommendation: RankedDishRecommendation;
  safety_passport: SafetyPassport;
}

export interface RestaurantSummary {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  lat: number;
  lng: number;
  rating: number;
  open_hours: string;
  is_open: boolean;
  price_band: number;
  distance_km: number;
  travel_minutes: number;
  estimated_eta_minutes: number;
  matching_dish_count: number;
  min_matching_price: number | null;
  max_matching_price: number | null;
}

export interface RestaurantSearchResponse {
  results: RestaurantSummary[];
  total: number;
  applied_diet: string;
  applied_allergens: string[];
  allergen_disclaimer: string;
  top_recommendations: RankedDishRecommendation[];
  trade_off_proposals: TradeOffProposal[];
}

export interface DishResponse {
  id: string;
  restaurant_id: string;
  name: string;
  veg_type: string;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  price: number;
  prep_minutes: number;
  rating: number;
  eta_minutes: number;
  is_safe: boolean;
  safety_violations: string[];
  safety_passport: SafetyPassport | null;
}

export interface RestaurantMenuResponse {
  restaurant: RestaurantSummary;
  dishes: DishResponse[];
  allergen_disclaimer: string;
  recommended_dishes: RankedDishRecommendation[];
}

export interface CartItemResponse {
  dish_id: string;
  dish_name: string;
  veg_type: string;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  unit_price: number;
  prep_minutes: number;
  quantity: number;
  line_total: number;
  is_safe: boolean;
  safety_violations: string[];
}

export interface CartResponse {
  cart_id: string;
  version: number;
  restaurant_id: string | null;
  restaurant_name: string | null;
  restaurant_is_open: boolean | null;
  items: CartItemResponse[];
  subtotal: number;
  distance_km: number | null;
  eta_minutes: number | null;
  requires_high_value_approval: boolean;
  budget_overrun: boolean;
  default_budget: number | null;
  is_safe: boolean;
  safety_violations: string[];
  allergen_disclaimer: string;
}

export interface OrderConfirmationResponse {
  confirmation_id: string;
  cart_version: number;
  restaurant_id: string;
  restaurant_name: string;
  items: CartItemResponse[];
  total_amount: number;
  eta_minutes: number;
  max_budget: number | null;
  default_budget: number | null;
  budget_overrun: boolean;
  budget_warning_acked: boolean;
  approval_stage: 'STANDARD' | 'HIGH_VALUE_PENDING' | 'HIGH_VALUE_APPROVED' | string;
  requires_high_value_approval: boolean;
  requires_budget_overrun_approval: boolean;
  disclosure: string[];
  expires_at: string;
  allergen_disclaimer: string;
  safety_passport: SafetyPassport | null;
}

export interface OrderItemSnapshotResponse {
  dish_id: string;
  dish_name: string;
  veg_type: string;
  jain_friendly: boolean;
  allergens: string[];
  unit_price: number;
  prep_minutes: number;
  quantity: number;
  line_total: number;
}

export interface OrderResponse {
  id: string;
  restaurant_id: string;
  restaurant_name: string;
  confirmation_id: string;
  status: OrderLifecycleStatus | string;
  stored_status: string;
  cancellable: boolean;
  delivery_address: string;
  delivery_lat: number;
  delivery_lng: number;
  total_amount: number;
  eta_minutes: number;
  placed_at: string;
  cancelled_at: string | null;
  items: OrderItemSnapshotResponse[];
  allergen_disclaimer: string;
}

export interface OrderListResponse {
  orders: OrderResponse[];
}

export interface ToolTraceEvent {
  call_id: string;
  tool_name: string;
  arguments: Record<string, unknown>;
  status: 'started' | 'succeeded' | 'error' | 'blocked';
  latency_ms: number | null;
  error_code: string | null;
  error_message: string | null;
  result_summary: string | null;
}

export interface UsageMetrics {
  model_used: string | null;
  fallback_used: boolean;
  model_calls: number;
  tool_calls: number;
  retries: number;
  prompt_tokens: number;
  output_tokens: number;
  total_tokens: number;
  latency_ms: number;
}

export interface PendingConsent {
  confirmation_id: string;
  user_id: string;
  conversation_id: string;
  cart_version: number;
  restaurant_id: string;
  total_amount: number;
  expires_at: string;
  approval_stage: string;
  budget_overrun: boolean;
  budget_warning_acked: boolean;
  max_budget: number | null;
}

export interface ConversationConstraints {
  diet_override: string | null;
  additional_allergens: string[];
  city: string | null;
  explicit_max_total_budget: number | null;
  max_unit_price: number | null;
  max_eta_minutes: number | null;
  cuisine: string | null;
  min_spice: number | null;
  max_spice: number | null;
  preferred_spice: number | null;
  min_rating: number | null;
  quantity: number | null;
  priority: PriorityMode | null;
}

export interface ConversationState {
  constraints: ConversationConstraints;
  active_restaurant_id: string | null;
  last_dish_id: string | null;
  last_recommendations: Record<string, unknown>[];
  pending_trade_offs: TradeOffProposal[];
  pending_consent: PendingConsent | null;
  last_model_used: string | null;
}

export interface GenieMessageResponse {
  id: string;
  conversation_id: string;
  role: 'user' | 'assistant';
  content: string;
  metadata: {
    tool_traces?: ToolTraceEvent[];
    recommendations?: RankedDishRecommendation[];
    safety_passport?: SafetyPassport | null;
    trade_off_proposals?: TradeOffProposal[];
    order_preview?: OrderConfirmationResponse | null;
    clarification_required?: boolean;
    confirmation_required?: boolean;
    pending_consent?: PendingConsent | null;
    metrics?: UsageMetrics;
    order_placed?: OrderResponse;
  };
  created_at: string;
}

export interface GenieConversationSummary {
  id: string;
  title: string;
  pending_confirmation_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface GenieConversationDetail {
  id: string;
  title: string;
  state: ConversationState;
  pending_confirmation_id: string | null;
  messages: GenieMessageResponse[];
  created_at: string;
  updated_at: string;
}

export interface PreferenceMemorySummary {
  has_history: boolean;
  contributing_orders: number;
  excluded_cancelled_orders: number;
  average_order_total: number | null;
  typical_spice_level: number | null;
  preferred_cuisines: { cuisine: string; order_count: number }[];
  frequent_dishes: {
    dish_id: string;
    dish_name: string;
    restaurant_id: string;
    total_quantity: number;
    order_count: number;
  }[];
  previous_restaurants: {
    restaurant_id: string;
    restaurant_name: string;
    order_count: number;
  }[];
  note: string;
}
