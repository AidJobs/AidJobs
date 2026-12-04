import { ExternalLink } from 'lucide-react';

/** Primary Apply control — same ink button as the home panel. */
export default function JobActions({
  applyUrl,
  orgLabel,
  closed,
}: {
  applyUrl: string;
  orgLabel: string;
  closed?: boolean;
}) {
  if (closed) return null;
  return (
    <a
      className="aj-ink-btn inline-flex items-center gap-2 no-underline"
      href={applyUrl}
      target="_blank"
      rel="noopener noreferrer"
    >
      Apply on {orgLabel}
      <ExternalLink size={13} strokeWidth={2} aria-hidden />
    </a>
  );
}
