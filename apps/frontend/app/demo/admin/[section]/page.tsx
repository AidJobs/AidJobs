import Link from 'next/link';
import { notFound } from 'next/navigation';

const SECTIONS: Record<string, { title: string; note: string; bullets?: string[] }> = {
  organisations: {
    title: 'Organisations',
    note: 'Kept plain until the organisation model (Gate 8) is in use. Sources still carry the organisation name today.',
    bullets: ['No organisations table in production yet.', 'Source rows and job rows hold org names as text.', 'This screen stays a placeholder in the demo.'],
  },
  settings: {
    title: 'Settings',
    note: 'Configuration that reflects reality after the security and crawler work of October–November 2026.',
    bullets: [
      'Meilisearch removed (23 Oct): public search is PostgreSQL.',
      'AI extraction removed from crawls (PR #58); Settings no longer claims AI is ready.',
      'Admin session cookie; agent never signs in on production checks.',
      'Render free plan sleeps; scheduled crawls run only while awake.',
      'All controls here are inert demo copy.',
    ],
  },
};

export function generateStaticParams() {
  return Object.keys(SECTIONS).map((section) => ({ section }));
}

export default function DemoAdminSection({ params }: { params: { section: string } }) {
  const s = SECTIONS[params.section];
  if (!s) notFound();
  return (
    <div className="mx-auto flex max-w-[1280px] flex-col gap-4 px-4 pb-24 pt-6 lg:px-8">
      <h1 className="dj-display" style={{ margin: 0 }}>
        {s.title}
      </h1>
      <div className="dj-card flex flex-col gap-3 p-5">
        <span className="dj-title">Demo notes</span>
        <span className="dj-muted">{s.note}</span>
        {s.bullets && (
          <ul className="dj-muted m-0 flex list-disc flex-col gap-1 pl-5">
            {s.bullets.map((b) => (
              <li key={b}>{b}</li>
            ))}
          </ul>
        )}
        <Link href="/demo/admin" className="dj-pill self-start">
          Back to the dashboard
        </Link>
      </div>
    </div>
  );
}
