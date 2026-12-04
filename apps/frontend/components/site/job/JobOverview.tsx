import { ChevronRight } from 'lucide-react';

/** Panel Overview: decision blurb + Read more (new tab). */
export default function JobOverview({
  blurb,
  loading,
  leafHref,
}: {
  blurb: string | null;
  loading?: boolean;
  leafHref: string;
}) {
  return (
    <section className="flex flex-col gap-2" aria-label="Role overview">
      <div className="aj-section-label" style={{ padding: '2px 0 0' }}>
        Overview
      </div>
      {loading && !blurb ? (
        <p className="aj-muted m-0">Loading overview…</p>
      ) : (
        <p
          className="m-0 leading-relaxed whitespace-pre-wrap"
          style={{ color: 'var(--text)', fontSize: 12 }}
        >
          {blurb}
        </p>
      )}
      <p className="m-0">
        <a
          href={leafHref}
          target="_blank"
          rel="noopener noreferrer"
          className="aj-text-btn inline-flex items-center gap-1 no-underline"
          style={{ fontSize: 12 }}
        >
          Read more
          <ChevronRight size={14} strokeWidth={1.8} aria-hidden />
        </a>
      </p>
    </section>
  );
}
