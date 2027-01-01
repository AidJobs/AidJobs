/**
 * @jest-environment node
 */
import fs from 'fs';
import path from 'path';
import * as loadJobs from '../site/loadJobs';
import { PAGE_SIZE, retryDelayMs } from '../site/loadJobs';
import { toRawJob } from '../site/toRawJob';

type Item = Record<string, unknown>;

function item(n: number, extra: Item = {}): Item {
  return {
    id: `job-${n}`,
    title: `Officer ${n}`,
    org_name: 'UNICEF',
    location_raw: 'Nairobi, Kenya',
    country_iso: 'KE',
    deadline: '2026-11-01',
    apply_url: `https://jobs.example.org/${n}`,
    last_seen_at: '2026-10-22T10:00:00+00:00',
    quality_score: 0.9,
    ...extra,
  };
}

describe('loadJobs helpers', () => {
  it('keeps only the shared helpers', () => {
    expect(Object.keys(loadJobs).sort()).toEqual([
      'OPEN_JOBS_TIMEOUT_MS',
      'PAGE_SIZE',
      'WARMING_MAX_ATTEMPTS',
      'WARMING_RETRY_DELAY_MS',
      'backendOrigin',
      'retryDelayMs',
    ]);
    expect(PAGE_SIZE).toBe(100);
  });

  it('computes retry backoff and honours Retry-After', () => {
    expect(retryDelayMs(0, null)).toBe(250);
    expect(retryDelayMs(1, null)).toBe(500);
    expect(retryDelayMs(0, '2')).toBe(2000);
  });

  it('leaves the sitemap on the light feed loader (T6-06)', () => {
    const source = fs.readFileSync(path.join(__dirname, '../../app/sitemap.ts'), 'utf8');
    expect(source).toContain('loadSitemapJobCount');
    expect(source).toContain('loadSitemapJobsRange');
  });
});

describe('toRawJob', () => {
  it('keeps only the fields the site uses', () => {
    expect(toRawJob(item(0))).toEqual({
      id: 'job-0',
      title: 'Officer 0',
      org: 'UNICEF',
      location: 'Nairobi, Kenya',
      country_iso: 'KE',
      is_remote: false,
      deadline: '2026-11-01',
      apply_url: 'https://jobs.example.org/0',
      last_seen_at: '2026-10-22T10:00:00+00:00',
      listed_on: null,
      roster_like: false,
      // UX-32: org_type / ein_verified kept for hub membership in the composer.
      org_type: null,
      ein_verified: false,
      facts: {
        contract: null,
        grade: null,
        duration: null,
        openTo: null,
        remote: false,
        modality: null,
        language: 'English',
        sectors: [],
        sdgs: [],
        level: null,
        functions: [],
        rolling: false,
        roles: [],
        sector_primary: [],
        sdg_primary: [],
        sector_provenance: null,
      },
    });
  });

  it('whitelists org_type and ein_verified from search items for hub counts', () => {
    expect(toRawJob(item(0, { org_type: 'un', ein_verified: true }))).toMatchObject({
      org_type: 'un',
      ein_verified: true,
    });
    expect(toRawJob(item(1, { org_type: 12, ein_verified: 'yes' }))).toMatchObject({
      org_type: null,
      ein_verified: false,
    });
  });

  it('whitelists boolean is_remote from search items', () => {
    expect(toRawJob(item(0, { is_remote: true }))?.is_remote).toBe(true);
    expect(toRawJob(item(1, { is_remote: 'yes' }))?.is_remote).toBe(false);
  });

  it('keeps listed_on and roster_like from search cards', () => {
    expect(
      toRawJob(item(0, { listed_on: '2026-11-01T12:00:00+00:00', roster_like: true })),
    ).toMatchObject({
      listed_on: '2026-11-01',
      roster_like: true,
    });
  });

  it('keeps server facts and strips other enrichment fields', () => {
    const card = item(0, {
      facts: {
        contract: 'Fixed term',
        grade: 'P-3',
        duration: null,
        openTo: 'International',
        remote: false,
        language: 'English',
        sectors: ['Education'],
        sdgs: [{ goal: 4, name: 'Quality education', colour: '#C5192D' }],
        level: 'Mid-career',
        functions: [],
      },
      functional_role: ['should-not-pass'],
      quality_score: 0.9,
    });
    const job = toRawJob(card);
    expect(job?.facts).toMatchObject({
      contract: 'Fixed term',
      grade: 'P-3',
      sectors: ['Education'],
      level: 'Mid-career',
    });
    expect(job).not.toHaveProperty('functional_role');
    expect(job).not.toHaveProperty('quality_score');
  });

  it('drops a card with incomplete fields or a renamed org_name', () => {
    expect(toRawJob(item(0, { apply_url: null }))).toBeNull();
    const bad = item(0);
    delete bad.org_name;
    bad.orgName = 'UNICEF';
    expect(toRawJob(bad)).toBeNull();
  });
});
