/** @jest-environment node */

/**
 * T6-23 ISR caching close-out: these assertions fail on cd540fef and pass on the build.
 */
import fs from 'fs';
import path from 'path';
import { PAGE_REVALIDATE_S } from '@/lib/site/catalogueCache';
import { loadPublicJob } from '@/lib/site/loadPublicJob';

const root = path.join(__dirname, '..', '..');

function read(rel: string): string {
  return fs.readFileSync(path.join(root, rel), 'utf8');
}

describe('T6-23 job fetch cache', () => {
  const originalFetch = global.fetch;

  afterEach(() => {
    global.fetch = originalFetch;
  });

  it('server default fetch caches the public job for 21600s without a catalogue tag', async () => {
    const fetchSpy = jest.fn(async () => ({
      ok: false,
      status: 404,
      json: async () => ({}),
    })) as unknown as typeof fetch;
    global.fetch = fetchSpy;

    await loadPublicJob('11111111-1111-4111-8111-111111111111', {
      origin: 'http://example.test',
    });

    expect(fetchSpy).toHaveBeenCalledTimes(1);
    const init = fetchSpy.mock.calls[0]?.[1] as RequestInit & {
      next?: { revalidate?: number; tags?: string[] };
    };
    expect(init.next).toEqual({ revalidate: PAGE_REVALIDATE_S });
    expect(init.next?.tags).toBeUndefined();
    expect(JSON.stringify(init.next)).not.toContain('catalogue');
  });

  it('mock fetchImpl omits next so tests stay uncached', async () => {
    const fetchImpl = jest.fn(async () => ({
      ok: false,
      status: 404,
      json: async () => ({}),
    })) as unknown as typeof fetch;

    await loadPublicJob('11111111-1111-4111-8111-111111111111', {
      origin: 'http://example.test',
      fetchImpl,
    });

    const init = fetchImpl.mock.calls[0]?.[1] as RequestInit & { next?: unknown };
    expect(init.next).toBeUndefined();
  });

  it('source caches server loadPublicJob at PAGE_REVALIDATE_S with no catalogue tag', () => {
    const src = read('lib/site/loadPublicJob.ts');
    expect(src).toContain('PAGE_REVALIDATE_S');
    expect(src).toMatch(/next\s*=\s*\{\s*revalidate:\s*PAGE_REVALIDATE_S\s*\}/);
    expect(src).not.toContain('catalogueNext');
    expect(src).not.toMatch(/tags:\s*\[/);
  });
});

describe('T6-23 shared loaders and layout stats', () => {
  it('job page wraps the shared loader in React cache()', () => {
    const page = read('app/(site)/jobs/[slugId]/page.tsx');
    expect(page).toMatch(/import\s+\{\s*cache\b/);
    expect(page).toMatch(/const loadForParams = cache\(/);
  });

  it('landing route wraps the shared loader in React cache()', () => {
    const route = read('lib/site/landingRoute.tsx');
    expect(route).toMatch(/import\s+\{\s*cache\b/);
    expect(route).toMatch(/const loadFor = cache\(/);
  });

  it('site layout no longer loads catalogue stats; About and llms.txt still may', () => {
    const layout = read('app/(site)/layout.tsx');
    expect(layout).not.toContain('loadPublicCatalogStats');
    const about = read('app/(site)/about/page.tsx');
    const llms = read('app/llms.txt/route.ts');
    expect(about).toContain('loadPublicCatalogStats');
    expect(llms).toContain('loadPublicCatalogStats');
  });
});

describe('T6-23 one crawlable home job list', () => {
  it('home ships one first-page list and keeps the JSON seed', () => {
    const page = read('app/(site)/page.tsx');
    expect(page).toContain('InitialJobsScript');
    expect(page).toContain('initialSeed');
    expect(page).not.toContain('InitialJobsSeoList');
    expect(page).not.toContain('seoJobList');
  });

  it('PublicSite no longer unmounts every job anchor after ready', () => {
    const site = read('components/site/PublicSite.tsx');
    expect(site).not.toContain('seoJobList');
    expect(site).not.toContain('showSeoIsland && load !== \'ready\'');
    expect(site).toMatch(/href=\{jobPath\(job\.title,\s*job\.id\)\}/);
    expect(site).toContain('e.stopPropagation()');
    expect(site).toContain('prefetch={false}');
    expect(site).toContain('initialSeed');
  });

  it('SSR discovery seed is readable without window', () => {
    const hook = read('lib/site/useDiscoveryList.ts');
    expect(hook).toContain('initialSeed');
    expect(hook).not.toMatch(
      /function readSeed\(hasInitialJobs: boolean\): InitialJobsSeed \| null \{\s*if \(!hasInitialJobs \|\| typeof window === 'undefined'\) return null;/,
    );
  });
});

describe('T6-23 boot visible and 16 px inputs', () => {
  it('site.css does not hide .aj-zoom while boot is pending', () => {
    const css = read('components/site/site.css');
    expect(css).not.toMatch(
      /\.aj-root\[data-boot=['']pending['']\]\s+\.aj-zoom[\s\S]*visibility:\s*hidden/,
    );
  });

  it('.aj-composer-input and .aj-input are 16px', () => {
    const css = read('components/site/site.css');
    const composer = css.match(/\.aj-composer-input\s*\{[^}]+\}/);
    const input = css.match(/\.aj-input\s*\{[^}]+\}/);
    expect(composer?.[0]).toMatch(/font-size:\s*16px/);
    expect(composer?.[0]).not.toMatch(/font-size:\s*13px/);
    expect(input?.[0]).toMatch(/font-size:\s*16px/);
    expect(input?.[0]).not.toMatch(/font-size:\s*13px/);
  });
});

describe('T6-23 robots unchanged', () => {
  it('source still disallows Bytespider and allows *', () => {
    const robots = read('app/robots.ts');
    expect(robots).toContain("userAgent: 'Bytespider'");
    expect(robots).toContain("disallow: '/'");
    expect(robots).toContain("userAgent: '*'");
    expect(robots).toContain("allow: '/'");
  });
});
