import type { Metadata } from 'next';
import Link from 'next/link';
import StaticInfoPage from '@/components/site/StaticInfoPage';

export const metadata: Metadata = {
  title: 'Privacy | AidJobs',
  description:
    'AidJobs privacy: saved jobs stay on your device; we do not store recruiter contact details from job adverts as a contact database.',
  alternates: { canonical: '/privacy' },
};

export default function PrivacyPage() {
  return (
    <StaticInfoPage title="Privacy">
      <p className="m-0">
        <strong>Saved jobs</strong> are stored in your browser on this device only. Clearing site data or using another
        device removes them. AidJobs does not require an account to browse or save roles.
      </p>
      <p className="m-0">
        The public site loads open job listings from AidJobs servers so we can show search results, landings, and job
        pages. We use standard hosting and analytics appropriate to operating the site (including Vercel Analytics when
        enabled on production). We do not sell personal profiles of jobseekers.
      </p>
      <p className="m-0">
        Job pages may show organisation and role text that employers published on their own career sites. AidJobs does{' '}
        <strong>not</strong> store recruiters’ email addresses or phone numbers as a contactable database for outreach.
        Apply links go to the employer.
      </p>
      <p className="m-0">
        If you report a problem with a listing, use the report link on the job page or email care@aidjobs.co. See also{' '}
        <Link href="/about">About</Link> for employer opt-out and takedown.
      </p>
    </StaticInfoPage>
  );
}
