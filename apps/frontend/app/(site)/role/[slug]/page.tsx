import { LandingPage, landingGenerateMetadata, generateEmptyStaticParams } from '@/lib/site/landingRoute';

export const revalidate = 21600;
export const maxDuration = 60;
export function generateStaticParams() {
  return generateEmptyStaticParams();
}
export const generateMetadata = landingGenerateMetadata('role');
const Page = LandingPage('role');
export default Page;
