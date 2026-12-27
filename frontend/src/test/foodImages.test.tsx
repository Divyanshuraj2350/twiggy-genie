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
    expect(getFoodImage('Mysore Masala Dosa (Regular)', 'veg')?.src).toBe('/images/optimized/dosa.svg');
    expect(getFoodImage('Idli Sambar', 'veg')?.src).toBe('/images/optimized/idli-sambar.svg');
    expect(getFoodImage('Gulab Jamun (Half)', 'veg')?.src).toBe('/images/optimized/gulab-jamun.svg');
    expect(getFoodImage('Pav Bhaji', 'veg')?.src).toBe('/images/optimized/pav-bhaji.svg');
    expect(getFoodImage('Medu Vada', 'veg')?.src).toBe('/images/optimized/medu-vada.svg');
  });

  it('maps all 15 newly added categories with strict diet separation', () => {
    expect(getFoodImage('Crab Masala', 'nonveg')?.src).toBe('/images/optimized/crab-masala.svg');
    expect(getFoodImage('Fish Fry', 'nonveg')?.src).toBe('/images/optimized/fish-fry.svg');
    expect(getFoodImage('Prawn Curry', 'nonveg')?.src).toBe('/images/optimized/prawn-curry.svg');
    expect(getFoodImage('Grilled Chicken Bowl', 'nonveg')?.src).toBe('/images/optimized/grilled-chicken-bowl.svg');
    expect(getFoodImage('Veg Thali (Coastal)', 'veg')?.src).toBe('/images/optimized/veg-thali.svg');
    expect(getFoodImage('Veg Thali', 'veg')?.src).toBe('/images/optimized/veg-thali.svg');
    expect(getFoodImage('Millet Khichdi', 'veg')?.src).toBe('/images/optimized/millet-khichdi.svg');
    expect(getFoodImage('Paneer Tikka Salad', 'veg')?.src).toBe('/images/optimized/paneer-tikka-salad.svg');
    expect(getFoodImage('Sprouts Chaat', 'veg')?.src).toBe('/images/optimized/sprouts-chaat.svg');
    expect(getFoodImage('Quinoa Salad', 'veg')?.src).toBe('/images/optimized/quinoa-salad.svg');
    expect(getFoodImage('Egg Biryani', 'egg')?.src).toBe('/images/optimized/egg-biryani.svg');
    expect(getFoodImage('Mutton Biryani', 'nonveg')?.src).toBe('/images/optimized/mutton-biryani.svg');
    expect(getFoodImage('Rasmalai', 'veg')?.src).toBe('/images/optimized/rasmalai.svg');
    expect(getFoodImage('Rava Upma', 'veg')?.src).toBe('/images/optimized/rava-upma.svg');
    expect(getFoodImage('Veg Manchurian', 'veg')?.src).toBe('/images/optimized/veg-manchurian.svg');
    expect(getFoodImage('Bhel Puri', 'veg')?.src).toBe('/images/optimized/bhel-puri.svg');
  });

  it('distinguishes paneer biryani, veg biryani, and chicken biryani strictly', () => {
    expect(getFoodImage('Paneer Biryani', 'veg')?.src).toBe('/images/optimized/paneer-biryani.svg');
    expect(getFoodImage('Veg Dum Biryani', 'veg')?.src).toBe('/images/optimized/veg-biryani.svg');
    expect(getFoodImage('Hyderabadi Chicken Biryani', 'nonveg')?.src).toBe(
      '/images/optimized/chicken-biryani.svg',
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
  it('renders representative lazy-loaded image and gracefully falls back on load error', () => {
    render(<FoodImage dishName="Masala Dosa" vegType="veg" />);
    const img = screen.getByRole('img', { name: /representative photo of masala dosa/i });
    expect(img).toHaveAttribute('loading', 'lazy');
    expect(img).toHaveAttribute('src', '/images/optimized/dosa.svg');
    expect(screen.getByText('Dish illustration')).toBeInTheDocument();

    fireEvent.error(img);
    expect(screen.getByRole('img', { name: /no representative photo for masala dosa/i })).toBeInTheDocument();
  });
});
