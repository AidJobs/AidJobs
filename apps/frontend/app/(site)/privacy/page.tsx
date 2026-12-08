import type { Metadata } from 'next';
import Link from 'next/link';
import StaticInfoPage from '@/components/site/StaticInfoPage';

export const metadata: Metadata = {
  title: 'Privacy | AidJobs',
  description:
    'How AidJobs handles data: saved roles on your device, no sale of jobseeker profiles, and clear rules as employer tools launch.',
  alternates: { canonical: '/privacy' },
};

export default function PrivacyPage() {
  return (
    <StaticInfoPage title="Privacy">
      <p className="m-0">
        <strong>Saved roles</strong> are stored in your browser on this device only. Clearing site data or using another
        device removes them. You do not need an account to browse or save roles.
      </p>
      <p className="m-0">
        <strong>Jobseekers.</strong> We do not sell personal profiles of jobseekers. The public site loads open role
        listings from AidJobs so we can show search results, landings, and role pages. We use standard hosting and
        analytics appropriate to operating the site.
      </p>
      <p className="m-0">
        <strong>Organizations and recruiters.</strong> As AidJobs adds employer and recruiter tools, we will handle
        organisation and recruiter account data under enterprise-grade practices: used to operate the product, not sold
        as a contact database for unrelated outreach. Details for that product surface will be published before or as
        those tools launch.
      </p>
      <p className="m-0">
        If you need a listing reviewed, use Report on the role page or email care@aidjobs.co. Employers can also request
        opt-out or takedown via <Link href="/about">About</Link>.
      </p>
    </StaticInfoPage>
  );
}
