import type { ReactNode } from 'react';
import SiteRootClient from './SiteRootClient';

/** Server shell: client settings chrome around public site pages (FOUC script is in root layout head). */
export default function SiteChrome({ fontClasses, children }: { fontClasses: string; children: ReactNode }) {
  return <SiteRootClient fontClasses={fontClasses}>{children}</SiteRootClient>;
}
