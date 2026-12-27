import React, { useState } from 'react';
import { Utensils } from 'lucide-react';
import { getFoodImage } from '../lib/foodImages';

interface FoodImageProps {
  dishName: string;
  vegType?: string | null;
  jainFriendly?: boolean;
  className?: string;
  /** Compact thumbnail mode hides the small "Representative" badge overlay. */
  thumbnail?: boolean;
}

export const FoodImage: React.FC<FoodImageProps> = ({
  dishName,
  vegType,
  jainFriendly = false,
  className = 'h-28 w-full',
  thumbnail = false,
}) => {
  const [failed, setFailed] = useState(false);
  const match = getFoodImage(dishName, vegType, jainFriendly);

  if (!match || failed) {
    return (
      <div
        role="img"
        aria-label={`No representative photo for ${dishName}`}
        className={`flex items-center justify-center rounded-lg border border-neutral-200 bg-neutral-100 text-neutral-400 ${className}`}
      >
        <Utensils className={thumbnail ? 'h-4 w-4' : 'h-6 w-6'} aria-hidden="true" />
      </div>
    );
  }

  return (
    <div className={`relative overflow-hidden rounded-lg bg-neutral-100 ${className}`}>
      <img
        src={match.src}
        alt={match.alt}
        loading="lazy"
        decoding="async"
        onError={() => setFailed(true)}
        className="h-full w-full object-cover"
      />
      {!thumbnail && (
        <span className="pointer-events-none absolute bottom-1.5 right-1.5 rounded bg-black/55 px-1.5 py-0.5 text-[9px] font-medium text-white">
          Representative photo
        </span>
      )}
    </div>
  );
};
