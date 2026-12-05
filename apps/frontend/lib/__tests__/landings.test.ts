/**
 * @jest-environment node
 */

import {
  assignOrgSlugs,
  countryLandingSlug,
  pathFor,
  sha1Hex,
  slugifyLabel,
} from '../site/landingPaths';
import {
  buildLandingJsonLd,
  landingIntro,
  landingTitle,
  loadLanding,
  loadLandingsCatalog,
  type LandingDetail,
} from '../site/landings';
import { EMPTY_FACTS } from '../site/facts';

describe('landingPaths', () => {
  it('slugifies labels like the backend', () => {
    expect(slugifyLabel('WASH & water')).toBe('wash-water');
    expect(slugifyLabel('Finance, Accounting & Audit')).toBe('finance-accounting-audit');
    expect(countryLandingSlug('KE')).toBe('ke');
    expect(pathFor('org', 'unicef')).toBe('/org/unicef');
    expect(pathFor('hub', 'un')).toBe('/hubs/un');
    expect(pathFor('role', 'finance-accounting-audit')).toBe('/role/finance-accounting-audit');
  });

  it('matches hashlib.sha1 for org collision suffixes', () => {
    expect(sha1Hex('ACME (Kenya)').slice(0, 6)).toBe('684911');
    const slugs = assignOrgSlugs(['ACME (Kenya)', 'ACME Kenya']);
    expect(slugs.get('ACME (Kenya)')).not.toBe(slugs.get('ACME Kenya'));
    expect(slugs.get('ACME (Kenya)')?.startsWith('acme-kenya')).toBe(true);
  });
});

describe('landings loaders', () => {
  it('loads catalog items and index_on', async () => {
    const impl: typeof fetch = async () =>
      new Response(
        JSON.stringify({
          status: 'ok',
          data: {
            index_on: 5,
            items: [
              {
                kind: 'org',
                slug: 'unicef',
                label: 'UNICEF',
                count: 12,
                indexable: true,
                path: '/org/unicef',
                last_seen_at: '2026-12-01T12:00:00+00:00',
              },
              {
                kind: 'country',
                slug: 'ke',
                label: 'KE',
                count: 3,
                indexable: false,
                path: '/country/ke',
                last_seen_at: null,
              },
            ],
          },
        }),
        { status: 200, headers: { 'content-type': 'application/json' } },
      );
    const { items, indexOn } = await loadLandingsCatalog({
      origin: 'https://backend.example',
      timeoutMs: 5000,
      fetchImpl: impl,
    });
    expect(indexOn).toBe(5);
    expect(items).toHaveLength(2);
    expect(items[0].path).toBe('/org/unicef');
    expect(items[1].indexable).toBe(false);
  });

  it('loads a landing detail and maps jobs', async () => {
    const impl: typeof fetch = async () =>
      new Response(
        JSON.stringify({
          status: 'ok',
          data: {
            kind: 'org',
            slug: 'unicef',
            label: 'UNICEF',
            count: 1,
            indexable: true,
            path: '/org/unicef',
            last_seen_at: '2026-12-01T12:00:00+00:00',
            jobs: [
              {
                id: '59622800-1234-5678-9abc-def012345678',
                title: 'Child Protection Officer',
                org_name: 'UNICEF',
                location_raw: 'Nairobi',
                country_iso: 'KE',
                is_remote: false,
                deadline: '2026-12-20',
                apply_url: 'https://example.org/apply',
                last_seen_at: '2026-12-01T12:00:00+00:00',
                facts: { functions: ['Programme'], roles: [] },
              },
            ],
          },
        }),
        { status: 200, headers: { 'content-type': 'application/json' } },
      );
    const result = await loadLanding('org', 'unicef', {
      origin: 'https://backend.example',
      timeoutMs: 5000,
      fetchImpl: impl,
    });
    expect(result.kind).toBe('ok');
    if (result.kind !== 'ok') return;
    expect(result.landing.jobs).toHaveLength(1);
    expect(result.landing.jobs[0].org).toBe('UNICEF');
    expect(landingTitle('org', 'UNICEF')).toBe('UNICEF jobs | AidJobs');
    expect(landingIntro('org', 'UNICEF', 1)).toContain('1 open role');
  });

  it('returns missing on 404', async () => {
    const impl: typeof fetch = async () => new Response('', { status: 404 });
    const result = await loadLanding('hub', 'charity', {
      origin: 'https://backend.example',
      timeoutMs: 5000,
      fetchImpl: impl,
    });
    expect(result).toEqual({ kind: 'missing' });
  });
});

describe('landing JSON-LD', () => {
  it('emits CollectionPage ItemList of job URLs, not JobPosting', () => {
    const landing: LandingDetail = {
      kind: 'sector',
      slug: 'health',
      label: 'Health',
      count: 1,
      indexable: true,
      path: '/sector/health',
      last_seen_at: null,
      jobs: [
        {
          id: '59622800-1234-5678-9abc-def012345678',
          title: 'Health Officer',
          org: 'WHO',
          location: null,
          country_iso: null,
          is_remote: false,
          deadline: null,
          apply_url: 'https://example.org/apply',
          last_seen_at: null,
          facts: { ...EMPTY_FACTS, sectors: ['Health'] },
        },
      ],
    };
    const json = buildLandingJsonLd(landing, 'https://www.aidjobs.co') as {
      '@type': string;
      mainEntity: { '@type': string; itemListElement: Array<{ url: string }> };
    };
    expect(json['@type']).toBe('CollectionPage');
    expect(json.mainEntity['@type']).toBe('ItemList');
    expect(JSON.stringify(json)).not.toContain('JobPosting');
    expect(json.mainEntity.itemListElement[0].url).toContain('/jobs/health-officer-');
  });
});

describe('landing load hardening', () => {
  it('does not put landing chevrons on filter OptionList rows', () => {
    const fs = require('fs') as typeof import('fs');
    const path = require('path') as typeof import('path');
    const root = path.join(__dirname, '../..');
    const site = fs.readFileSync(path.join(root, 'components/site/PublicSite.tsx'), 'utf8');
    // OptionList itself must not render landing links (href may still exist for the side menu).
    const optionList = site.slice(site.indexOf('export function OptionList'), site.indexOf('function JobRow'));
    expect(optionList).not.toContain('aj-option-land');
    expect(optionList).not.toContain('ChevronRight');
    expect(optionList).not.toContain('<Link');
  });

  it('landing routes fail calmly instead of throwing', () => {
    const fs = require('fs') as typeof import('fs');
    const path = require('path') as typeof import('path');
    const root = path.join(__dirname, '../..');
    const route = fs.readFileSync(path.join(root, 'lib/site/landingRoute.tsx'), 'utf8');
    expect(route).toContain('LandingUnavailableView');
    expect(route).not.toContain('throw new Error(result.message)');
  });
});

describe('Package D title-fact clear row', () => {
  it('uses All open roles only on Contract; Level and Open to keep Not stated', () => {
    const fs = require('fs') as typeof import('fs');
    const path = require('path') as typeof import('path');
    const root = path.join(__dirname, '../..');
    const site = fs.readFileSync(path.join(root, 'components/site/PublicSite.tsx'), 'utf8');
    expect(site).toContain("const ALL_OPEN_ROLES_LABEL = 'All open roles'");
    expect(site).toContain('allOpenRoles = false');
    expect(site).toContain('key: `${f}-all-open-roles`');
    expect(site).toMatch(/facetSection\(\s*'contract'[\s\S]*?true,\s*true,/);
    // Level / Open to: no omitNone + allOpenRoles (defaults); Not stated remains selectable.
    const afterContract = site.slice(site.indexOf("facetSection(\n      'level'"));
    expect(afterContract).toMatch(/facetSection\(\s*'level'[\s\S]*?\[\.\.\.LEVELS\],\s*\),/);
    expect(afterContract).not.toMatch(/facetSection\(\s*'level'[\s\S]*?true,\s*true,/);
    expect(afterContract).not.toMatch(/facetSection\(\s*'openTo'[\s\S]*?true,\s*true,/);
    expect(site).toContain('&ldquo;Not stated&rdquo; means the title does not say');
  });
});

