import type { Metadata } from 'next';
import Link from 'next/link';
import StaticInfoPage from '@/components/site/StaticInfoPage';
import { formatStatsLine, loadPublicCatalogStats } from '@/lib/site/publicStats';
import { SITE_URL } from '@/lib/site/siteUrl';

export const revalidate = 21600;

export const metadata: Metadata = {
  title: 'About AidJobs',
  description:
    'AidJobs is the AI-driven hiring and talent platform for the nonprofit sector and international development.',
  alternates: { canonical: '/about' },
};

export default async function AboutPage() {
  const mail = `mailto:care@aidjobs.co?subject=${encodeURIComponent('AidJobs listing opt-out or takedown')}`;
  const stats = await loadPublicCatalogStats();
  return (
    <StaticInfoPage title="AidJobs">
      <p className="m-0">
        AidJobs is the <strong>AI-driven hiring and talent platform</strong> for the nonprofit sector and organizations
        across the international development ecosystem.
      </p>
      <p className="m-0">
        We bring together intelligent hiring technology, talent discovery and live opportunity data to help
        mission-driven organizations find and attract the right people, while enabling candidates to discover
        opportunities across nonprofits, charities, foundations, NGOs and international development, navigate their
        careers and make better-informed decisions.
      </p>
      {stats ? (
        <p className="m-0">
          <strong>Live catalogue.</strong> {formatStatsLine(stats).replace(/^Live catalogue:\s*/, '')}
        </p>
      ) : null}
      <p id="for-organizations" className="m-0">
        <strong>For organizations:</strong> Reduce recruitment costs and time-to-hire, eliminate process inefficiencies
        and direct more resources towards the mission.
      </p>
      <p id="for-talent" className="m-0">
        <strong>For talent:</strong> One place to explore opportunities, understand skills alignment and discover career
        paths across nonprofits and international development.
      </p>
      <p className="m-0">
        Browse the <Link href="/hubs/nonprofit">nonprofit hub</Link>, <Link href="/country/us">United States</Link>{' '}
        page, and <Link href="/hubs/un">UN hub</Link>.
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
