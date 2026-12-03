import { LandingPage, landingGenerateMetadata } from '@/lib/site/landingRoute';

export const revalidate = 600;
export const maxDuration = 60;
export const generateMetadata = landingGenerateMetadata('function');
const Page = LandingPage('function');
export default Page;
