'use client';

import { useEffect } from 'react';
import { jobPath } from '@/lib/site/jobPath';
import type { LandingKind } from '@/lib/site/landingPaths';
import {
  isDocumentReload,
  recordRecentJob,
  recordRecentLanding,
} from '@/lib/site/recentHistory';

/** Record a landing open once on mount; skips raw browser reloads. */
export function RecordRecentLanding({
  kind,
  path,
  label,
}: {
  kind: LandingKind;
  path: string;
  label: string;
}) {
  useEffect(() => {
    if (isDocumentReload()) return;
    if (!path || !label) return;
    recordRecentLanding({ kind, path, label });
  }, [kind, path, label]);
  return null;
}

/** Record a job leaf open once on mount; skips raw browser reloads. */
export function RecordRecentJob({
  id,
  title,
  org,
}: {
  id: string;
  title: string;
  org: string;
}) {
  useEffect(() => {
    if (isDocumentReload()) return;
    if (!id || !title) return;
    recordRecentJob({
      id,
      title,
      org,
      href: jobPath(title, id),
    });
  }, [id, title, org]);
  return null;
}
