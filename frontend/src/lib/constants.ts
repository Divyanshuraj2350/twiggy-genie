import type { CanonicalAllergen, Diet, OrderLifecycleStatus } from '../types/api';

export const CITIES = ['Bengaluru', 'Chennai', 'Delhi', 'Hyderabad', 'Mumbai', 'Pune'] as const;

export const CUISINES = [
  'South Indian',
  'North Indian',
  'Chinese',
  'Street Food',
  'Healthy',
  'Biryani',
  'Seafood',
  'Desserts',
] as const;

export const DIETS: { value: Diet; label: string; description: string }[] = [
  { value: 'veg', label: 'Vegetarian', description: 'Plant-based & dairy dishes only' },
  { value: 'jain', label: 'Jain', description: 'Vegetarian & Jain-friendly dishes only' },
  { value: 'eggetarian', label: 'Eggetarian', description: 'Vegetarian & egg dishes' },
  { value: 'nonveg', label: 'Non-Veg', description: 'All categories subject to allergens' },
];

export const ALLERGENS: { value: CanonicalAllergen; label: string }[] = [
  { value: 'dairy', label: 'Dairy' },
  { value: 'egg', label: 'Egg' },
  { value: 'gluten', label: 'Gluten' },
  { value: 'peanut', label: 'Peanut' },
  { value: 'shellfish', label: 'Shellfish' },
  { value: 'soy', label: 'Soy' },
  { value: 'tree_nut', label: 'Tree Nut' },
];

export const LIFECYCLE_STEPS: { status: OrderLifecycleStatus; label: string }[] = [
  { status: 'PLACED', label: 'Placed' },
  { status: 'ACCEPTED', label: 'Accepted' },
  { status: 'PREPARING', label: 'Preparing' },
  { status: 'OUT_FOR_DELIVERY', label: 'Out for Delivery' },
  { status: 'DELIVERED', label: 'Delivered' },
];

export const ALLERGEN_DISCLAIMER =
  'Allergen checks use catalogue-listed allergens only and cannot guarantee freedom from real-world kitchen cross-contamination.';

export const TOKEN_STORAGE_KEY = 'twiggy_genie_jwt';
