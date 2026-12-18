import { Star } from 'lucide-react';

interface AidJobsLogoProps {
  className?: string;
  starSize?: number;
  showWordmark?: boolean;
  wordmarkSize?: number;
}

/** Lucide star (sage) plus optional “aidjobs.co” wordmark. Favicon stays star-only. */
export default function AidJobsLogo({
  className = '',
  starSize = 22,
  showWordmark = true,
  wordmarkSize = 17,
}: AidJobsLogoProps) {
  return (
    <span className={['inline-flex items-center gap-2', className].filter(Boolean).join(' ')}>
      <Star
        size={starSize}
        strokeWidth={2}
        style={{ color: 'var(--sage-7, #4e8f42)' }}
        aria-hidden={showWordmark ? true : undefined}
      />
      {showWordmark ? (
        <span style={{ fontSize: wordmarkSize, fontWeight: 700, letterSpacing: '-0.01em' }}>aidjobs.co</span>
      ) : null}
    </span>
  );
}