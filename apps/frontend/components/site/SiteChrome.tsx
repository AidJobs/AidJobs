import type { ReactNode } from 'react';
import SiteRootClient from './SiteRootClient';
import SiteSettingsScript from './SiteSettingsScript';

/** Server shell: FOUC script + client settings chrome around public site pages. */
export default function SiteChrome({ fontClasses, children }: { fontClasses: string; children: ReactNode }) {
  return (
    <SiteRootClient fontClasses={fontClasses} settingsScript={<SiteSettingsScript />}>
      {children}
    </SiteRootClient>
  );
}