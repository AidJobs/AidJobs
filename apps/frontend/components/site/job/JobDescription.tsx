/** Full role description — shared panel density (12px body via .aj-root). */
export default function JobDescription({
  body,
  label = 'About this role',
}: {
  body: string;
  label?: string;
}) {
  return (
    <section className="flex flex-col gap-2" aria-label={label}>
      <div className="aj-section-label" style={{ padding: '2px 0 0' }}>
        {label}
      </div>
      <div className="m-0 whitespace-pre-wrap leading-relaxed" style={{ color: 'var(--text)' }}>
        {body}
      </div>
    </section>
  );
}
