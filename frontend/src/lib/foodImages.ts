export interface FoodImageMatch {
  src: string;
  alt: string;
  isRepresentative: true;
}

interface ImageRule {
  id: string;
  /** Exact normalized base-name matches (checked before substring keywords). */
  exactNames: readonly string[];
  /** Allowed dish veg_type values (never assign nonveg photos to veg/jain dishes). */
  allowedVegTypes: readonly string[];
  /** Substring patterns that must NOT appear in the dish name. */
  excludeTerms?: readonly string[];
  /**
 * Local original vector SVG dish illustrations served from frontend/public/images/optimized/.
 */
  src: string;
  /** Clear representative alt text label. */
  label: string;
}

const BASE_PATH = '/images/optimized';

/**
 * Deterministic, safety-strict dish-to-image mapping table.
 * Ordered from most specific to more general so paneer biryani, veg biryani,
 * and chicken biryani never collide, and nonveg photos never display for veg/jain dishes.
 */
const IMAGE_RULES: readonly ImageRule[] = [
  {
    id: 'paneer-biryani',
    exactNames: ['paneer biryani'],
    allowedVegTypes: ['veg'],
    src: `${BASE_PATH}/paneer-biryani.svg`,
    label: 'Representative photo of paneer biryani',
  },
  {
    id: 'veg-biryani',
    exactNames: ['veg dum biryani', 'veg biryani', 'vegetable biryani'],
    allowedVegTypes: ['veg'],
    excludeTerms: ['chicken', 'mutton', 'egg', 'paneer', 'fish', 'prawn'],
    src: `${BASE_PATH}/veg-biryani.svg`,
    label: 'Representative photo of vegetable dum biryani',
  },
  {
    id: 'chicken-biryani',
    exactNames: ['hyderabadi chicken biryani', 'chicken biryani'],
    allowedVegTypes: ['nonveg'],
    excludeTerms: ['veg', 'paneer', 'egg', 'mutton'],
    src: `${BASE_PATH}/chicken-biryani.svg`,
    label: 'Representative photo of chicken biryani',
  },
  {
    id: 'chicken-curry',
    exactNames: ['butter chicken', 'chettinad chicken'],
    allowedVegTypes: ['nonveg'],
    excludeTerms: ['veg', 'paneer', 'egg'],
    src: `${BASE_PATH}/chicken-curry.svg`,
    label: 'Representative photo of chicken curry',
  },
  {
    id: 'chicken-kathi-roll',
    exactNames: ['chicken kathi roll'],
    allowedVegTypes: ['nonveg'],
    excludeTerms: ['veg', 'paneer', 'egg'],
    src: `${BASE_PATH}/chicken-kathi-roll.svg`,
    label: 'Representative photo of chicken kathi roll',
  },
  {
    id: 'paneer-curry',
    exactNames: ['paneer butter masala', 'kadai paneer'],
    allowedVegTypes: ['veg'],
    excludeTerms: ['chicken', 'mutton', 'egg', 'biryani'],
    src: `${BASE_PATH}/paneer-curry.svg`,
    label: 'Representative photo of paneer curry',
  },
  {
    id: 'dal-makhani',
    exactNames: ['dal makhani'],
    allowedVegTypes: ['veg'],
    src: `${BASE_PATH}/dal-makhani.svg`,
    label: 'Representative photo of dal makhani',
  },
  {
    id: 'chole-bhature',
    exactNames: ['chole bhature'],
    allowedVegTypes: ['veg'],
    src: `${BASE_PATH}/chole-bhature.svg`,
    label: 'Representative photo of chole bhature',
  },
  {
    id: 'mysore-masala-dosa',
    exactNames: ['mysore masala dosa', 'masala dosa'],
    allowedVegTypes: ['veg'],
    excludeTerms: ['chicken', 'egg', 'mutton'],
    src: `${BASE_PATH}/dosa.svg`,
    label: 'Representative photo of masala dosa',
  },
  {
    id: 'idli-sambar',
    exactNames: ['idli sambar'],
    allowedVegTypes: ['veg'],
    src: `${BASE_PATH}/idli-sambar.svg`,
    label: 'Representative photo of idli sambar',
  },
  {
    id: 'medu-vada',
    exactNames: ['medu vada'],
    allowedVegTypes: ['veg'],
    excludeTerms: ['pav'],
    src: `${BASE_PATH}/medu-vada.svg`,
    label: 'Representative photo of medu vada',
  },
  {
    id: 'pav-bhaji',
    exactNames: ['pav bhaji'],
    allowedVegTypes: ['veg'],
    src: `${BASE_PATH}/pav-bhaji.svg`,
    label: 'Representative photo of pav bhaji',
  },
  {
    id: 'veg-hakka-noodles',
    exactNames: ['veg hakka noodles'],
    allowedVegTypes: ['veg'],
    excludeTerms: ['chicken', 'egg', 'prawn', 'shrimp'],
    src: `${BASE_PATH}/veg-noodles.svg`,
    label: 'Representative photo of veg hakka noodles',
  },
  {
    id: 'schezwan-fried-rice',
    exactNames: ['schezwan fried rice'],
    allowedVegTypes: ['veg'],
    excludeTerms: ['chicken', 'egg', 'prawn', 'shrimp'],
    src: `${BASE_PATH}/fried-rice.svg`,
    label: 'Representative photo of schezwan fried rice',
  },
  {
    id: 'gulab-jamun',
    exactNames: ['gulab jamun'],
    allowedVegTypes: ['veg'],
    src: `${BASE_PATH}/gulab-jamun.svg`,
    label: 'Representative photo of gulab jamun',
  },
  {
    id: 'crab-masala',
    exactNames: ['crab masala'],
    allowedVegTypes: ['nonveg'],
    excludeTerms: ['veg', 'paneer'],
    src: `${BASE_PATH}/crab-masala.svg`,
    label: 'Representative photo of crab masala',
  },
  {
    id: 'fish-fry',
    exactNames: ['fish fry'],
    allowedVegTypes: ['nonveg'],
    excludeTerms: ['veg', 'paneer'],
    src: `${BASE_PATH}/fish-fry.svg`,
    label: 'Representative photo of fish fry',
  },
  {
    id: 'prawn-curry',
    exactNames: ['prawn curry'],
    allowedVegTypes: ['nonveg'],
    excludeTerms: ['veg', 'paneer'],
    src: `${BASE_PATH}/prawn-curry.svg`,
    label: 'Representative photo of prawn curry',
  },
  {
    id: 'grilled-chicken-bowl',
    exactNames: ['grilled chicken bowl'],
    allowedVegTypes: ['nonveg'],
    excludeTerms: ['veg', 'paneer'],
    src: `${BASE_PATH}/grilled-chicken-bowl.svg`,
    label: 'Representative photo of grilled chicken bowl',
  },
  {
    id: 'veg-thali',
    exactNames: ['veg thali (coastal)', 'veg thali'],
    allowedVegTypes: ['veg'],
    excludeTerms: ['chicken', 'mutton', 'fish', 'prawn', 'nonveg'],
    src: `${BASE_PATH}/veg-thali.svg`,
    label: 'Representative photo of vegetarian thali',
  },
  {
    id: 'millet-khichdi',
    exactNames: ['millet khichdi'],
    allowedVegTypes: ['veg'],
    src: `${BASE_PATH}/millet-khichdi.svg`,
    label: 'Representative photo of millet khichdi',
  },
  {
    id: 'paneer-tikka-salad',
    exactNames: ['paneer tikka salad'],
    allowedVegTypes: ['veg'],
    excludeTerms: ['chicken', 'egg', 'mutton'],
    src: `${BASE_PATH}/paneer-tikka-salad.svg`,
    label: 'Representative photo of paneer tikka salad',
  },
  {
    id: 'sprouts-chaat',
    exactNames: ['sprouts chaat'],
    allowedVegTypes: ['veg'],
    src: `${BASE_PATH}/sprouts-chaat.svg`,
    label: 'Representative photo of sprouts chaat',
  },
  {
    id: 'quinoa-salad',
    exactNames: ['quinoa salad'],
    allowedVegTypes: ['veg'],
    src: `${BASE_PATH}/quinoa-salad.svg`,
    label: 'Representative photo of quinoa salad',
  },
  {
    id: 'egg-biryani',
    exactNames: ['egg biryani'],
    allowedVegTypes: ['egg'],
    excludeTerms: ['chicken', 'mutton', 'paneer'],
    src: `${BASE_PATH}/egg-biryani.svg`,
    label: 'Representative photo of egg biryani',
  },
  {
    id: 'mutton-biryani',
    exactNames: ['mutton biryani'],
    allowedVegTypes: ['nonveg'],
    excludeTerms: ['veg', 'paneer', 'egg', 'chicken'],
    src: `${BASE_PATH}/mutton-biryani.svg`,
    label: 'Representative photo of mutton biryani',
  },
  {
    id: 'rasmalai',
    exactNames: ['rasmalai'],
    allowedVegTypes: ['veg'],
    src: `${BASE_PATH}/rasmalai.svg`,
    label: 'Representative photo of rasmalai',
  },
  {
    id: 'rava-upma',
    exactNames: ['rava upma'],
    allowedVegTypes: ['veg'],
    src: `${BASE_PATH}/rava-upma.svg`,
    label: 'Representative photo of rava upma',
  },
  {
    id: 'veg-manchurian',
    exactNames: ['veg manchurian'],
    allowedVegTypes: ['veg'],
    excludeTerms: ['chicken', 'egg', 'prawn'],
    src: `${BASE_PATH}/veg-manchurian.svg`,
    label: 'Representative photo of veg manchurian',
  },
  {
    id: 'bhel-puri',
    exactNames: ['bhel puri'],
    allowedVegTypes: ['veg'],
    src: `${BASE_PATH}/bhel-puri.svg`,
    label: 'Representative photo of bhel puri',
  },
];

/**
 * Strip trailing portion/style qualifiers like "(Regular)", "(Large)", "(Half)".
 */
export function normalizeDishBaseName(dishName: string): string {
  return dishName
    .replace(/\s*\([^)]*\)\s*$/g, '')
    .replace(/\s+/g, ' ')
    .trim()
    .toLowerCase();
}

/**
 * Deterministically resolve a representative local food photograph for a dish.
 * Returns `null` when no accurate, diet-compatible photograph is available so the UI
 * renders a neutral fallback rather than a misleading or unsafe image.
 */
export function getFoodImage(
  dishName: string,
  vegType?: string | null,
  jainFriendly = false,
): FoodImageMatch | null {
  if (!dishName || !dishName.trim()) return null;

  const normalized = normalizeDishBaseName(dishName);
  // If veg_type is unknown, never assign nonveg images.
  const effectiveVegType = jainFriendly ? 'veg' : (vegType?.trim().toLowerCase() ?? 'unknown');

  for (const rule of IMAGE_RULES) {
    if (!rule.exactNames.includes(normalized)) continue;
    if (rule.excludeTerms?.some((term) => normalized.includes(term))) continue;
    if (effectiveVegType === 'unknown') {
      // Only allow veg-safe photos when veg_type is unknown (e.g. preference summary).
      if (!rule.allowedVegTypes.includes('veg')) continue;
    } else if (!rule.allowedVegTypes.includes(effectiveVegType)) {
      continue;
    }
    return {
      src: rule.src,
      alt: rule.label,
      isRepresentative: true,
    };
  }

  return null;
}
