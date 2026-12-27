# Visual Asset Attribution & Licensing

## 1. Primary Representative Food Photography (30 Optimized WebP Files — `1.77 MB` total)

Served locally from `frontend/public/images/optimized/*.webp` (no external image URLs at runtime). Covers **`2,243 / 3,000` (`74.8%`)** of catalogue dishes across portion/style variants (`Regular`, `Large`, `Special`, `Half`, `Combo`).

- **Declared Source / License:** Repository owner confirms these photographs were obtained from licensed stock photography distributors (such as Pexels) that permit reuse.
- **Documentation Limitation:** Individual per-file source URLs, photographer names, and downloadable license receipts were not retained locally inside the original JPG headers/folder. Automated metadata scan detected generic metadata/copyright markers in 20 of 37 raw JPGs without recoverable per-photo URLs. No source URLs or author credits have been fabricated.
- **Safety Disclaimer:** All photographs are **representative visuals only** and do **not** verify actual restaurant dishes, ingredients, or allergen safety. Diet/jain/egg/nonveg separation is enforced deterministically in `frontend/src/lib/foodImages.ts`.

## 2. Secondary Fallback Illustrations (30 Original SVG Files — `72.9 KB` total)

Served locally from `frontend/public/images/optimized/*.svg` (`640×400`).

- **Author:** Twiggy Genie project contributors
- **License:** Project license (original artwork; zero third-party assets)
- **Fallback Chain:** Representative `.webp` photo → original `.svg` illustration → neutral `<Utensils />` icon (zero broken image icons).

## 3. Excluded Originals (`frontend/raw-assets/`)

The 37 original high-resolution JPGs (`97.15 MB`) in `frontend/raw-assets/food/` and the duplicate staging copy in `frontend/raw-assets/optimized/` remain **git-ignored** and excluded from both the public repository and production build.
