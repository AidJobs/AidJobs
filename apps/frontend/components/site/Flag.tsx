import { hasFlag } from 'country-flag-icons';

export default function Flag({ iso, title }: { iso: string | null; title?: string | null }) {
  if (!iso || !hasFlag(iso)) return null;
  const label = title ?? iso;
  return (
    <img
      src={`/flags/${iso}.svg`}
      className="aj-flag"
      alt={label}
      title={label}
      loading="lazy"
      decoding="async"
      width={16}
      height={11}
    />
  );
}