import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { FoodImage } from '../components/FoodImage';
import { getFoodImage, normalizeDishBaseName } from '../lib/foodImages';

describe('foodImages mapping utility', () => {
  it('strips trailing portion qualifiers during normalization', () => {
    expect(normalizeDishBaseName('Mysore Masala Dosa (Regular)')).toBe('mysore masala dosa');
    expect(normalizeDishBaseName('  Paneer Biryani (Large)  ')).toBe('paneer biryani');
  });

  it('maps dosa, idli, and other supported dishes accurately', () => {
    expect(getFoodImage('Mysore Masala Dosa (Regular)', 'veg')?.src).toBe('/images/optimized/dosa.webp');
    expect(getFoodImage('Idli Sambar', 'veg')?.src).toBe('/images/optimized/idli-sambar.webp');
    expect(getFoodImage('Gulab Jamun (Half)', 'veg')?.src).toBe('/images/optimized/gulab-jamun.webp');
    expect(getFoodImage('Pav Bhaji', 'veg')?.src).toBe('/images/optimized/pav-bhaji.webp');
    expect(getFoodImage('Medu Vada', 'veg')?.src).toBe('/images/optimized/medu-vada.webp');
  });

  it('maps all 15 newly added categories with strict diet separation', () => {
    expect(getFoodImage('Crab Masala', 'nonveg')?.src).toBe('/images/optimized/crab-masala.webp');
    expect(getFoodImage('Fish Fry', 'nonveg')?.src).toBe('/images/optimized/fish-fry.webp');
    expect(getFoodImage('Prawn Curry', 'nonveg')?.src).toBe('/images/optimized/prawn-curry.webp');
    expect(getFoodImage('Grilled Chicken Bowl', 'nonveg')?.src).toBe('/images/optimized/grilled-chicken-bowl.webp');
    expect(getFoodImage('Veg Thali (Coastal)', 'veg')?.src).toBe('/images/optimized/veg-thali.webp');
    expect(getFoodImage('Veg Thali', 'veg')?.src).toBe('/images/optimized/veg-thali.webp');
    expect(getFoodImage('Millet Khichdi', 'veg')?.src).toBe('/images/optimized/millet-khichdi.webp');
    expect(getFoodImage('Paneer Tikka Salad', 'veg')?.src).toBe('/images/optimized/paneer-tikka-salad.webp');
    expect(getFoodImage('Sprouts Chaat', 'veg')?.src).toBe('/images/optimized/sprouts-chaat.webp');
    expect(getFoodImage('Quinoa Salad', 'veg')?.src).toBe('/images/optimized/quinoa-salad.webp');
    expect(getFoodImage('Egg Biryani', 'egg')?.src).toBe('/images/optimized/egg-biryani.webp');
    expect(getFoodImage('Mutton Biryani', 'nonveg')?.src).toBe('/images/optimized/mutton-biryani.webp');
    expect(getFoodImage('Rasmalai', 'veg')?.src).toBe('/images/optimized/rasmalai.webp');
    expect(getFoodImage('Rava Upma', 'veg')?.src).toBe('/images/optimized/rava-upma.webp');
    expect(getFoodImage('Veg Manchurian', 'veg')?.src).toBe('/images/optimized/veg-manchurian.webp');
    expect(getFoodImage('Bhel Puri', 'veg')?.src).toBe('/images/optimized/bhel-puri.webp');
  });

  it('distinguishes paneer biryani, veg biryani, and chicken biryani strictly', () => {
    expect(getFoodImage('Paneer Biryani', 'veg')?.src).toBe('/images/optimized/paneer-biryani.webp');
    expect(getFoodImage('Veg Dum Biryani', 'veg')?.src).toBe('/images/optimized/veg-biryani.webp');
    expect(getFoodImage('Hyderabadi Chicken Biryani', 'nonveg')?.src).toBe(
      '/images/optimized/chicken-biryani.webp',
    );
  });

  it('never returns nonveg or egg photographs for veg, jain, or unknown veg_type dishes', () => {
    expect(getFoodImage('Hyderabadi Chicken Biryani', 'veg')).toBeNull();
    expect(getFoodImage('Hyderabadi Chicken Biryani', 'veg', true)).toBeNull();
    expect(getFoodImage('Hyderabadi Chicken Biryani', null)).toBeNull();
    expect(getFoodImage('Mutton Biryani', 'veg')).toBeNull();
    expect(getFoodImage('Crab Masala', 'veg')).toBeNull();
    expect(getFoodImage('Egg Biryani', 'veg')).toBeNull();
    expect(getFoodImage('Egg Biryani', null)).toBeNull();
    expect(getFoodImage('Chicken Kathi Roll', 'veg')).toBeNull();
    expect(getFoodImage('Butter Chicken', 'veg')).toBeNull();
  });

  it('returns null for unmatched dishes instead of misleading photos', () => {
    expect(getFoodImage('Egg Fried Rice', 'egg')).toBeNull();
    expect(getFoodImage('Veg Fried Rice', 'veg')).toBeNull();
    expect(getFoodImage('Rogan Josh', 'nonveg')).toBeNull();
  });
});

describe('FoodImage component', () => {
  it('renders representative WebP photo, falls back to SVG illustration, then neutral icon', () => {
    render(<FoodImage dishName="Masala Dosa" vegType="veg" />);
    const img = screen.getByRole('img', { name: /representative photo of masala dosa/i });
    expect(img).toHaveAttribute('loading', 'lazy');
    expect(img).toHaveAttribute('src', '/images/optimized/dosa.webp');
    expect(screen.getByText('Representative photo')).toBeInTheDocument();

    // First error falls back to original SVG illustration
    fireEvent.error(img);
    expect(img).toHaveAttribute('src', '/images/optimized/dosa.svg');
    expect(screen.getByText('Dish illustration')).toBeInTheDocument();

    // Second error falls back to neutral icon
    fireEvent.error(img);
    expect(screen.getByRole('img', { name: /no representative photo for masala dosa/i })).toBeInTheDocument();
  });
});
