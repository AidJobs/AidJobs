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
  LANDING_BRAND_LINE,
  landingDiscover,
  landingIntro,
  landingStatsLine,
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
                org_count: 1,
                indexable: true,
                path: '/org/unicef',
                last_seen_at: '2026-12-01T12:00:00+00:00',
              },
              {
                kind: 'country',
                slug: 'ke',
                label: 'KE',
                count: 3,
                org_count: 2,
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
    expect(items[0].org_count).toBe(1);
    expect(items[1].indexable).toBe(false);
    expect(items[1].org_count).toBe(2);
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
            org_count: 1,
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
    expect(landingTitle('hub', 'Nonprofit')).toBe('Nonprofit jobs | AidJobs');
    expect(landingTitle('hub', 'UN')).toBe('UN jobs | AidJobs');
    expect(landingTitle('hub', 'Foundation')).toBe('Foundation jobs | AidJobs');
    expect(landingTitle('hub', 'Remote nonprofit')).toBe('Remote nonprofit jobs | AidJobs');
    expect(landingTitle('state', 'California')).toBe('Nonprofit jobs in California | AidJobs');
    expect(landingTitle('country', 'US')).toBe('Nonprofit jobs in the United States | AidJobs');
    expect(landingDiscover('hub', 'Nonprofit')).toContain('charities');
    expect(landingDiscover('hub', 'Foundation')).toContain('philanthropy');
    expect(landingIntro('hub', 'Nonprofit')).toContain('nonprofit jobs');
    expect(LANDING_BRAND_LINE).toContain('AI hiring platform');
    expect(landingStatsLine(12, 4)).toBe('12 open roles · 4 organisations');
    expect(result.landing.org_count).toBe(1);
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
      org_count: 1,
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
    // OptionList itself must not render landing links (hrefs may exist for composer later).
    const optionList = site.slice(site.indexOf('export function OptionList'), site.indexOf('function JobRow'));
    expect(optionList).not.toContain('aj-option-land');
    expect(optionList).not.toContain('ChevronRight');
    expect(optionList).not.toContain('<Link');
  });

  it('landing routes throw on backend failure so ISR never caches a 200 unavailable page (T6-02)', () => {
    const fs = require('fs') as typeof import('fs');
    const path = require('path') as typeof import('path');
    const root = path.join(__dirname, '../..');
    const route = fs.readFileSync(path.join(root, 'lib/site/landingRoute.tsx'), 'utf8');
    expect(route).toContain('throw new Error(result.message)');
    expect(route).not.toContain('LandingUnavailableView');
    expect(fs.existsSync(path.join(root, 'components/site/LandingUnavailableView.tsx'))).toBe(false);
  });

  it('landing chrome is branded and shareable', () => {
    const fs = require('fs') as typeof import('fs');
    const path = require('path') as typeof import('path');
    const root = path.join(__dirname, '../..');
    const view = fs.readFileSync(path.join(root, 'components/site/LandingPageView.tsx'), 'utf8');
    const shell = fs.readFileSync(path.join(root, 'components/site/LandingShell.tsx'), 'utf8');
    const share = fs.readFileSync(path.join(root, 'components/site/LandingShare.tsx'), 'utf8');
    const css = fs.readFileSync(path.join(root, 'components/site/site.css'), 'utf8');
    const route = fs.readFileSync(path.join(root, 'lib/site/landingRoute.tsx'), 'utf8');
    const site = fs.readFileSync(path.join(root, 'components/site/PublicSite.tsx'), 'utf8');
    expect(view).toContain('AidJobsLogo');
    expect(view).toContain('LandingShare');
    expect(view).toContain('LandingShell');
    expect(view).toContain('LANDING_BRAND_LINE');
    expect(view).toContain('landingStatsLine');
    expect(view).toContain('Search with AI');
    expect(view).toContain('Always confirm details with the employer');
    expect(view).not.toContain("from employers’ own sites");
    expect(view).toContain('aj-landing');
    expect(view).toContain('most recently seen');
    expect(shell).toContain('SideMenu');
    expect(shell).toContain('?saved=1');
    expect(site).toContain("params.get('saved') !== '1'");
    expect(share).toContain('navigator.share');
    expect(share).toContain('wa.me');
    expect(share).toContain('linkedin.com/sharing');
    expect(css).toContain('.aj-landing-job');
    expect(css).toContain('.aj-landing-shown');
    expect(route).toContain('/brand/og-image.png');
    expect(route).toContain('summary_large_image');
  });
});

describe('Package D title-fact clear row', () => {
  it('uses All open roles on Contract, Any level on Level, International-only on Open to', () => {
    const fs = require('fs') as typeof import('fs');
    const path = require('path') as typeof import('path');
    const root = path.join(__dirname, '../..');
    const site = fs.readFileSync(path.join(root, 'components/site/PublicSite.tsx'), 'utf8');
    expect(site).toContain("const ALL_OPEN_ROLES_LABEL = 'All open roles'");
    expect(site).toContain("const ANY_LEVEL_LABEL = 'Any level'");
    expect(site).toContain('allOpenRoles = false');
    expect(site).toContain('key: `${f}-all-open-roles`');
    expect(site).toMatch(/facetSection\(\s*'contract'[\s\S]*?true,\s*true,/);
    expect(site).toMatch(/facetSection\(\s*'level'[\s\S]*?true,\s*true,\s*ANY_LEVEL_LABEL,/);
    expect(site).toContain("j.facts.openTo === 'International' ? 'International' : NONE");
    expect(site).toContain("() => 'International candidates'");
    const afterOpenTo = site.slice(site.indexOf("facetSection(\n      'openTo'"));
    expect(afterOpenTo).toMatch(
      /facetSection\(\s*'openTo'[\s\S]*?undefined,\s*true,\s*false,\s*ALL_OPEN_ROLES_LABEL,\s*MENU_DIGRAPHS\.openTo,/,
    );
    expect(afterOpenTo).not.toMatch(/facetSection\(\s*'openTo'[\s\S]*?true,\s*true,/);
    expect(site).toContain("OPEN_TO_SECTION_HINT = 'International candidates; leave blank for any.'");
    expect(site).toContain("() => 'International candidates'");
    expect(site).not.toContain('Nationals of the country');
  });

  it('Package E: Fellowship Award icon, All open jobs label, contract clash tip', () => {
    const fs = require('fs') as typeof import('fs');
    const path = require('path') as typeof import('path');
    const root = path.join(__dirname, '../..');
    const site = fs.readFileSync(path.join(root, 'components/site/PublicSite.tsx'), 'utf8');
    const chips = fs.readFileSync(path.join(root, 'components/site/job/JobFactChips.tsx'), 'utf8');
    const leaf = fs.readFileSync(path.join(root, 'components/site/JobPageView.tsx'), 'utf8');
    expect(site).toContain('Fellowship: <Award');
    expect(site).toContain("label: 'All open roles'");
    expect(site).toContain('contractChipHint(job.title, job.facts.contract)');
    expect(site).toContain('title={job.title}');
    expect(chips).toContain('contractChipHint(title ??');
    expect(leaf).toContain('title={job.title}');
  });
});

describe('Side menu footer', () => {
  it('pins theme and accessibility at the bottom of the rail', () => {
    const fs = require('fs') as typeof import('fs');
    const path = require('path') as typeof import('path');
    const menu = fs.readFileSync(path.join(__dirname, '../../components/site/SideMenu.tsx'), 'utf8');
    expect(menu).toContain('flex h-full min-h-0 w-full flex-col');
    expect(menu).toContain('mt-auto flex shrink-0');
    expect(menu).toContain('ThemeToggle');
    expect(menu).toContain('AccessibilityPanel');
  });
});

describe('Facet section hints', () => {
  it('uses one-liners and omits hint body from collapsed pop-outs', () => {
    const fs = require('fs') as typeof import('fs');
    const path = require('path') as typeof import('path');
    const root = path.join(__dirname, '../..');
    const site = fs.readFileSync(path.join(root, 'components/site/PublicSite.tsx'), 'utf8');
    const menu = fs.readFileSync(path.join(root, 'components/site/SideMenu.tsx'), 'utf8');
    expect(site).toContain("CONTRACT_SECTION_HINT = 'Type of appointment from the listing.'");
    expect(site).toContain("LEVEL_SECTION_HINT = 'Seniority from UN grades and title words.'");
    expect(site).toContain("OPEN_TO_SECTION_HINT = 'International candidates; leave blank for any.'");
    expect(site).toContain("WORK_SECTION_HINT = 'Remote or home-based; leave blank for any.'");
    expect(site).toContain("LANGUAGE_SECTION_HINT = 'Language the advert is written in.'");
    expect(site).not.toContain('Read from titles and listing details when they name a type.');
    expect(site).not.toContain('levels come from UN grades (P, NO, G, D)');
    expect(site).toContain('Leave a section blank for any; choose several to combine.');
    // Pop-out shows title only — no section.hint paragraph in the portal body.
    expect(menu).not.toMatch(/\{section\.hint && \(/);
  });
});

