import { descriptionBlocks } from '@/lib/site/jobDescriptionBlocks';
import { safeHttpUrl } from '@/lib/site/safeHttpUrl';

/** Full role description — shared panel density; section heads bold. */
export default function JobDescription({
  body,
  label = 'About this role',
  missing,
  applyUrl,
  orgLabel,
}: {
  body?: string | null;
  label?: string;
  /** When the crawler has no stored description. */
  missing?: boolean;
  applyUrl?: string;
  orgLabel?: string;
}) {
  const applyHref = safeHttpUrl(applyUrl);
  if (missing || !(body ?? '').trim()) {
    return (
      <section className="flex flex-col gap-2" aria-label={label}>
        <div className="aj-section-label" style={{ padding: '2px 0 0' }}>
          {label}
        </div>
        <p className="aj-muted m-0 leading-relaxed">
          The full vacancy text is not stored on AidJobs for this job yet
          {orgLabel ? ` — open Apply on ${orgLabel} to read it on the employer site` : ''}.
        </p>
        {applyHref && orgLabel && (
          <p className="m-0">
            <a
              className="aj-text-btn inline-flex no-underline"
              href={applyHref}
              target="_blank"
              rel="noopener noreferrer"
              style={{ fontSize: 12 }}
            >
              Open vacancy on {orgLabel}
            </a>
          </p>
        )}
      </section>
    );
  }

  const blocks = descriptionBlocks(body!);

  return (
    <section className="flex flex-col gap-2" aria-label={label}>
      <div className="aj-section-label" style={{ padding: '2px 0 0' }}>
        {label}
      </div>
      <div className="flex flex-col gap-2" style={{ color: 'var(--text)' }}>
        {blocks.map((b, i) =>
          b.kind === 'heading' ? (
            <h3
              key={`h-${i}`}
              className="m-0"
              style={{ fontSize: 12, fontWeight: 700, lineHeight: 1.4 }}
            >
              {b.text}
            </h3>
          ) : (
            <p key={`p-${i}`} className="m-0 whitespace-pre-wrap leading-relaxed">
              {b.text}
            </p>
          ),
        )}
      </div>
    </section>
  );
}
