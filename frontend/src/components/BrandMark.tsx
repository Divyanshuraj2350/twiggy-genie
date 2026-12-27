import React from 'react';

interface BrandMarkProps {
  size?: number;
  className?: string;
}

/**
 * Original SVG brand mark combining a food cloche silhouette and an AI sparkle.
 */
export const BrandMark: React.FC<BrandMarkProps> = ({ size = 32, className = '' }) => (
  <svg
    width={size}
    height={size}
    viewBox="0 0 40 40"
    fill="none"
    aria-hidden="true"
    className={`shrink-0 ${className}`}
  >
    <rect width="40" height="40" rx="10" fill="#EA580C" />
    <path
      d="M10 25.5C10 19.977 14.477 15.5 20 15.5C25.523 15.5 30 19.977 30 25.5H10Z"
      fill="#FFFFFF"
    />
    <rect x="8.5" y="26.5" width="23" height="2.6" rx="1.3" fill="#FFF7ED" />
    <circle cx="20" cy="13.8" r="1.7" fill="#FFFFFF" />
    <path
      d="M29.5 8.5L30.5 11.2L33.2 12.2L30.5 13.2L29.5 15.9L28.5 13.2L25.8 12.2L28.5 11.2L29.5 8.5Z"
      fill="#FDE68A"
    />
  </svg>
);
