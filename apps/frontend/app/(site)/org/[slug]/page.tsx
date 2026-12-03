import { LandingPage, landingGenerateMetadata } from '@/lib/site/landingRoute';

export const revalidate = 600;
export const maxDuration = 60;
export const generateMetadata = landingGenerateMetadata('org');
const Page = LandingPage('org');
export default Page;
