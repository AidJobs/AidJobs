import { LandingPage, landingGenerateMetadata, landingMaxDuration, landingRevalidate } from '@/lib/site/landingRoute';

export const revalidate = landingRevalidate;
export const maxDuration = landingMaxDuration;
export const generateMetadata = landingGenerateMetadata('hub');
export default LandingPage('hub');
