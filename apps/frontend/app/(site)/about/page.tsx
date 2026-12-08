import type { Metadata } from 'next';
import Link from 'next/link';
import StaticInfoPage from '@/components/site/StaticInfoPage';
import { SITE_URL } from '@/lib/site/siteUrl';

export const metadata: Metadata = {
  title: 'About AidJobs',
  description:
    'AidJobs is a mission-sector jobs directory: open nonprofit, charity, foundation, NGO, and UN roles from employers’ own career sites.',
  alternates: { canonical: '/about' },
};

export default function AboutPage() {
  const mail = `mailto:care@aidjobs.co?subject=${encodeURIComponent('AidJobs listing opt-out or takedown')}`;
  return (
    <StaticInfoPage title="About AidJobs">
      <p className="m-0">
        AidJobs is a <strong>mission-sector jobs directory</strong>. We list open roles at nonprofits, charities,
        foundations, NGOs, and United Nations employers, read from the organisations’ own career sites. Each listing
        shows what we captured (including deadlines when the employer publishes one) and sends you to apply on the
        employer site. AidJobs is not the employer’s application system.
      </p>
      <p className="m-0">
        Our public focus is <strong>nonprofit and charity careers in the United States</strong>, with{' '}
        <Link href="/hubs/un">UN jobs</Link> and international development as a parallel track. Browse the{' '}
        <Link href="/hubs/nonprofit">US nonprofit hub</Link>, <Link href="/country/us">United States</Link> country
        page, organisation pages, and US state pages when enough roles encode a state.
      </p>
      <p className="m-0">
        Sources are crawled on a polite schedule. Listings expire when the employer deadline passes or when a complete
        crawl no longer sees the role. Counts on hubs and landings are derived from open roles in the index.
      </p>
      <p className="m-0">
        Product direction (talent discovery and hiring tools for mission-driven organisations) may grow over time. The
        live site today is the employer-direct jobs directory described above — not an applicant tracking system and not
        a generative AI matcher on the public browse surface.
      </p>
      <h2 className="aj-landing-title m-0" style={{ fontSize: 18 }}>
        Employer opt-out and takedown
      </h2>
      <p className="m-0">
        If you represent an organisation and want a listing removed or a careers site excluded from future crawls, email{' '}
        <a href={mail}>care@aidjobs.co</a> with the organisation name, the careers URL, and the AidJobs page URL if you
        have one. We will confirm and act on legitimate requests.
      </p>
      <p className="m-0 aj-muted" style={{ fontSize: 12 }}>
        Site: {SITE_URL}
      </p>
    </StaticInfoPage>
  );
}
