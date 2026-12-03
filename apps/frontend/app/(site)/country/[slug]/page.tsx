import { LandingPage, landingGenerateMetadata } from '@/lib/site/landingRoute';

export const revalidate = 600;
export const maxDuration = 60;
export const generateMetadata = landingGenerateMetadata('country');
const Page = LandingPage('country');
export default Page;
