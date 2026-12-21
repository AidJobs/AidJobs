/**
 * @jest-environment node
 *
 * T6-26: AWS Amplify Gen 3 preview host-support controls.
 */
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { NextRequest } from 'next/server';
import {
  BOOTSTRAP_PLACEHOLDER_SITE_URL,
  formatAmplifyEnvIssues,
  isAmplifyPreviewEnv,
  validateAmplifyPreviewEnv,
} from '@/lib/site/amplifyPreviewEnv';
import { backendOrigin } from '@/lib/site/loadJobs';
import {
  handlePreviewCookieFixture,
  PREVIEW_COOKIE_FIXTURE_ENABLED,
} from '@/lib/site/previewCookieFixture';
import {
  BAKED_LG1_US_WINDOW,
  isLg1WindowActive,
  maybeThrowPreviewLg1,
} from '@/lib/site/previewLg1Hook';
import { alertSitemapZeroJobs } from '@/lib/site/sitemapAlert';
import { mayIndexHost, resolveSiteUrl } from '@/lib/site/siteUrl';
import { GET as previewCookieFixtureGet } from '@/app/api/internal/preview-cookie-fixture/route';
import robots from '@/app/robots';
import { middleware } from '@/middleware';

const FRONTEND_ROOT = path.resolve(__dirname, '../..');
const REPO_ROOT = path.resolve(FRONTEND_ROOT, '../..');

function stripJsoncLineComments(text: string): string {
  return text
    .split(/\r?\n/)
    .filter((line) => !line.trimStart().startsWith('//'))
    .join('\n');
}

function globToRegExp(pattern: string): RegExp {
  const escaped = pattern
    .replace(/[.+^${}()|[\]\\]/g, '\\$&')
    .replace(/\*\*\//g, '__GLOBSTAR_SLASH__')
    .replace(/\*\*/g, '__GLOBSTAR__')
    .replace(/\*/g, '[^/]*')
    .replace(/\?/g, '[^/]')
    .replace(/__GLOBSTAR_SLASH__/g, '(?:.*/)?')
    .replace(/__GLOBSTAR__/g, '.*');
  return new RegExp(`^${escaped}$`);
}

function matchesGitHubPaths(patterns: string[], filePath: string): boolean {
  const normalized = filePath.replace(/^\/+/, '');
  return patterns.some((p) => globToRegExp(p).test(normalized));
}

function parseWorkflowPushPaths(yamlText: string): string[] {
  const lines = yamlText.split(/\r?\n/);
  const paths: string[] = [];
  let inPaths = false;
  let pathsIndent = -1;
  for (const line of lines) {
    if (!inPaths) {
      const m = line.match(/^(\s*)paths:\s*$/);
      if (m) {
        inPaths = true;
        pathsIndent = m[1].length;
      }
      continue;
    }
    if (!line.trim() || line.trim().startsWith('#')) continue;
    const indent = (line.match(/^(\s*)/)?.[1] ?? '').length;
    if (indent <= pathsIndent) break;
    const item = line.match(/^\s*-\s+['"]?([^'"]+?)['"]?\s*$/);
    if (item) paths.push(item[1]);
  }
  return paths;
}

function matchesIgnoreRules(ignoreText: string, relPath: string): boolean {
  const normalized = relPath.replace(/^\/+/, '');
  let ignored = false;
  for (const rawLine of ignoreText.split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line || line.startsWith('#')) continue;
    const negated = line.startsWith('!');
    const pattern = negated ? line.slice(1) : line;
    const isDirRule = pattern.endsWith('/');
    const clean = pattern.replace(/^\/+/, '').replace(/\/+$/, '');
    let matched = false;
    if (isDirRule) {
      matched = normalized === clean || normalized.startsWith(`${clean}/`);
    } else if (clean.includes('/')) {
      matched = globToRegExp(clean).test(normalized);
    } else {
      const base = path.posix.basename(normalized);
      matched = globToRegExp(clean).test(base) || globToRegExp(clean).test(normalized);
    }
    if (matched) ignored = !negated;
  }
  return ignored;
}

describe('T6-26 root amplify.jsonc and packaging exclusions', () => {
  it('configures root npm ci, apps/frontend Next adapter, .amplify output, and no backend block', () => {
    const raw = fs.readFileSync(path.join(REPO_ROOT, 'amplify.jsonc'), 'utf8');
    const parsed = JSON.parse(stripJsoncLineComments(raw)) as {
      name: string;
      deploy: { install: string; build: string; output_directory: string };
      backend?: unknown;
    };

    expect(parsed.backend).toBeUndefined();
    expect(parsed.deploy.output_directory).toBe('.amplify');
    expect(parsed.deploy.install).toContain('npm ci');
    expect(parsed.deploy.install).toContain('package-lock.json');
    expect(parsed.deploy.install).toContain('../..');
    expect(parsed.deploy.build).toContain('scripts/amplify-env-check.mjs');
    expect(parsed.deploy.build).toContain('apps/frontend');
    expect(parsed.deploy.build).toContain('npx @aws-amplifygen3/adapter-nextjs');
  });

  it('keeps a single root lockfile, /.amplify/ out of git, and .nvmrc untouched', () => {
    expect(fs.existsSync(path.join(REPO_ROOT, 'package-lock.json'))).toBe(true);
    expect(fs.existsSync(path.join(FRONTEND_ROOT, 'package-lock.json'))).toBe(false);

    const gitignore = fs.readFileSync(path.join(REPO_ROOT, '.gitignore'), 'utf8');
    expect(gitignore).toContain('/.amplify/');

    const nvmrc = fs.readFileSync(path.join(REPO_ROOT, '.nvmrc'), 'utf8').trim();
    expect(nvmrc).toBe('20');
  });

  it('.amplifyignore excludes secrets, .env files, backend runtime, and docs while keeping frontend build inputs', () => {
    const ignoreText = fs.readFileSync(path.join(REPO_ROOT, '.amplifyignore'), 'utf8');

    const mustExclude = [
      '.env',
      '.env.local',
      '.env.production',
      'apps/backend/.env',
      'apps/backend/.env.local',
      'apps/frontend/.env.local',
      'lightsail.pem',
      'private.key',
      '.aws/credentials',
      'apps/backend/main.py',
      'apps/backend/scripts/lightsail_deploy.sh',
      'infra/lightsail/Caddyfile',
      'tools/survey/run.py',
      'docs/architecture/progress-ledger.md',
      'AGENTS.md',
      '.github/workflows/deploy-lightsail.yml',
      '.amplify/manifest.json',
      'apps/frontend/.next/BUILD_ID',
      'scripts/backup-aws-db.ps1',
      'scripts/check_docs_ledger.mjs',
      'scripts/build_ledger_w_index.mjs',
    ];
    for (const file of mustExclude) {
      expect({ file, ignored: matchesIgnoreRules(ignoreText, file) }).toEqual({
        file,
        ignored: true,
      });
    }

    const mustKeep = [
      'package.json',
      'package-lock.json',
      'amplify.jsonc',
      'apps/frontend/package.json',
      'apps/frontend/next.config.js',
      'apps/frontend/app/(site)/page.tsx',
      'apps/frontend/lib/site/amplifyPreviewEnv.js',
      'scripts/amplify-env-check.mjs',
    ];
    for (const file of mustKeep) {
      expect({ file, ignored: matchesIgnoreRules(ignoreText, file) }).toEqual({
        file,
        ignored: false,
      });
    }
  });
});

describe('T6-26 Amplify-preview-only fail-closed env check', () => {
  const validPostBootstrap: NodeJS.ProcessEnv = {
    AIDJOBS_AMPLIFY_PREVIEW: 'true',
    NEXT_PUBLIC_API_URL: 'https://api.aidjobs.co',
    NEXT_PUBLIC_SITE_URL: 'https://preview-ab12--aidjobs-frontend.amplify.app',
    AIDJOBS_AMPLIFY_VISIT_URL: 'https://preview-ab12--aidjobs-frontend.amplify.app',
    NEXT_PUBLIC_SITE_INDEXABLE: 'false',
    AIDJOBS_EDGE_RATE_SECRET: 'sentinel-edge-secret-do-not-print-9x4k',
  };

  it('leaves stub CI and Vercel completely unchanged', () => {
    const stubCiEnv: NodeJS.ProcessEnv = {
      NEXT_PUBLIC_API_URL: 'http://127.0.0.1:18080',
    };
    expect(isAmplifyPreviewEnv(stubCiEnv)).toBe(false);
    expect(resolveSiteUrl(stubCiEnv)).toBe('https://aid-jobs-frontend.vercel.app');
    expect(backendOrigin(stubCiEnv)).toBe('http://127.0.0.1:18080');

    const vercelProdEnv: NodeJS.ProcessEnv = {
      VERCEL: '1',
      NEXT_PUBLIC_API_URL: 'https://api.aidjobs.co',
      NEXT_PUBLIC_SITE_URL: 'https://www.aidjobs.co',
      NEXT_PUBLIC_SITE_INDEXABLE: 'true',
    };
    expect(isAmplifyPreviewEnv(vercelProdEnv)).toBe(false);
    expect(resolveSiteUrl(vercelProdEnv)).toBe('https://www.aidjobs.co');
    expect(backendOrigin(vercelProdEnv)).toBe('https://api.aidjobs.co');
    expect(mayIndexHost('www.aidjobs.co', '/')).toBe(true);
  });

  it('passes valid post-bootstrap Amplify preview env', () => {
    const result = validateAmplifyPreviewEnv(validPostBootstrap, { requirePreviewFlag: true });
    expect(result).toEqual({ ok: true, mode: 'post-bootstrap', issues: [] });
    expect(resolveSiteUrl(validPostBootstrap)).toBe(
      'https://preview-ab12--aidjobs-frontend.amplify.app',
    );
    expect(backendOrigin(validPostBootstrap)).toBe('https://api.aidjobs.co');
  });

  it('accepts https://preview-bootstrap.invalid only in bootstrap mode', () => {
    const bootstrapEnv: NodeJS.ProcessEnv = {
      ...validPostBootstrap,
      AIDJOBS_AMPLIFY_PREVIEW_MODE: 'bootstrap',
      NEXT_PUBLIC_SITE_URL: BOOTSTRAP_PLACEHOLDER_SITE_URL,
      AIDJOBS_AMPLIFY_VISIT_URL: undefined,
    };
    expect(validateAmplifyPreviewEnv(bootstrapEnv, { requirePreviewFlag: true }).ok).toBe(true);
    expect(resolveSiteUrl(bootstrapEnv)).toBe('https://preview-bootstrap.invalid');

    const postBootstrapWithPlaceholder: NodeJS.ProcessEnv = {
      ...validPostBootstrap,
      NEXT_PUBLIC_SITE_URL: BOOTSTRAP_PLACEHOLDER_SITE_URL,
    };
    const res = validateAmplifyPreviewEnv(postBootstrapWithPlaceholder);
    expect(res.ok).toBe(false);
    expect(res.issues).toEqual(
      expect.arrayContaining([
        { name: 'NEXT_PUBLIC_SITE_URL', code: 'placeholder_not_allowed' },
      ]),
    );
  });

  it('fails closed on missing API URL, missing SITE_URL, indexable=true, and missing edge secret', () => {
    const broken: NodeJS.ProcessEnv = {
      AIDJOBS_AMPLIFY_PREVIEW: 'true',
      NEXT_PUBLIC_SITE_INDEXABLE: 'true',
    };
    const res = validateAmplifyPreviewEnv(broken, { requirePreviewFlag: true });
    expect(res.ok).toBe(false);
    expect(res.issues).toEqual(
      expect.arrayContaining([
        { name: 'NEXT_PUBLIC_API_URL', code: 'missing' },
        { name: 'NEXT_PUBLIC_SITE_URL', code: 'missing' },
        { name: 'NEXT_PUBLIC_SITE_INDEXABLE', code: 'must_not_be_true' },
        { name: 'AIDJOBS_EDGE_RATE_SECRET', code: 'missing' },
      ]),
    );
    expect(() => resolveSiteUrl(broken)).toThrow(/NEXT_PUBLIC_SITE_URL/);
    expect(() => backendOrigin(broken)).toThrow(/NEXT_PUBLIC_API_URL/);
  });

  it.each([
    'https://www.aidjobs.co',
    'https://aidjobs.co',
    'https://aid-jobs-frontend.vercel.app',
    'https://preview-123.vercel.app',
    'https://localhost',
    'http://localhost:3000',
  ])('always rejects %s as preview SITE_URL in both bootstrap and post-bootstrap modes', (badUrl) => {
    for (const mode of ['bootstrap', 'post-bootstrap']) {
      const env: NodeJS.ProcessEnv = {
        ...validPostBootstrap,
        AIDJOBS_AMPLIFY_PREVIEW_MODE: mode,
        NEXT_PUBLIC_SITE_URL: badUrl,
        AIDJOBS_AMPLIFY_VISIT_URL: badUrl,
      };
      const res = validateAmplifyPreviewEnv(env);
      expect(res.ok).toBe(false);
      expect(res.issues.some((i) => i.name === 'NEXT_PUBLIC_SITE_URL')).toBe(true);
      expect(() => resolveSiteUrl(env)).toThrow(/NEXT_PUBLIC_SITE_URL/);
    }
  });

  it('requires exact Amplify Visit URL match in post-bootstrap mode and rejects localhost API URL', () => {
    const mismatch = validateAmplifyPreviewEnv({
      ...validPostBootstrap,
      NEXT_PUBLIC_SITE_URL: 'https://preview-other--aidjobs-frontend.amplify.app',
    });
    expect(mismatch.ok).toBe(false);
    expect(mismatch.issues).toContainEqual({
      name: 'NEXT_PUBLIC_SITE_URL',
      code: 'visit_url_mismatch',
    });

    const missingVisit = validateAmplifyPreviewEnv({
      ...validPostBootstrap,
      AIDJOBS_AMPLIFY_VISIT_URL: undefined,
    });
    expect(missingVisit.ok).toBe(false);
    expect(missingVisit.issues).toContainEqual({
      name: 'AIDJOBS_AMPLIFY_VISIT_URL',
      code: 'missing',
    });

    const localApiEnv: NodeJS.ProcessEnv = {
      ...validPostBootstrap,
      NEXT_PUBLIC_API_URL: 'http://127.0.0.1:18080',
    };
    expect(() => backendOrigin(localApiEnv)).toThrow(/NEXT_PUBLIC_API_URL/);
  });

  it('CLI script prints variable names only and never prints secret or URL values', () => {
    const scriptPath = path.join(REPO_ROOT, 'scripts/amplify-env-check.mjs');
    const secretSentinel = 'TOP_SECRET_VALUE_8831_ZZZ';
    const siteSentinel = 'https://www.aidjobs.co';

    // Passing run
    const passOut = execFileSync(process.execPath, [scriptPath], {
      env: {
        PATH: process.env.PATH,
        ...validPostBootstrap,
        AIDJOBS_EDGE_RATE_SECRET: secretSentinel,
      },
      encoding: 'utf8',
    });
    expect(passOut).toContain('NEXT_PUBLIC_SITE_URL');
    expect(passOut).toContain('AIDJOBS_EDGE_RATE_SECRET');
    expect(passOut).not.toContain(secretSentinel);
    expect(passOut).not.toContain('preview-ab12--aidjobs-frontend.amplify.app');
    expect(passOut).not.toContain('api.aidjobs.co');

    // Failing run
    let failStderr = '';
    try {
      execFileSync(process.execPath, [scriptPath], {
        env: {
          PATH: process.env.PATH,
          AIDJOBS_AMPLIFY_PREVIEW: 'true',
          NEXT_PUBLIC_API_URL: 'http://127.0.0.1:18080',
          NEXT_PUBLIC_SITE_URL: siteSentinel,
          NEXT_PUBLIC_SITE_INDEXABLE: 'true',
          AIDJOBS_EDGE_RATE_SECRET: secretSentinel,
        },
        encoding: 'utf8',
        stdio: 'pipe',
      });
      throw new Error('expected amplify-env-check.mjs to exit non-zero');
    } catch (err) {
      const e = err as { status?: number; stderr?: string; stdout?: string };
      expect(e.status).toBe(1);
      failStderr = `${e.stdout ?? ''}${e.stderr ?? ''}`;
    }
    expect(failStderr).toContain('NEXT_PUBLIC_API_URL');
    expect(failStderr).toContain('NEXT_PUBLIC_SITE_URL');
    expect(failStderr).toContain('NEXT_PUBLIC_SITE_INDEXABLE');
    expect(failStderr).not.toContain(secretSentinel);
    expect(failStderr).not.toContain(siteSentinel);
    expect(failStderr).not.toContain('127.0.0.1');

    // Pure formatter also emits names/codes only
    const formatted = formatAmplifyEnvIssues([{ name: 'AIDJOBS_EDGE_RATE_SECRET', code: 'missing' }]);
    expect(formatted).toContain('AIDJOBS_EDGE_RATE_SECRET');
    expect(formatted).not.toContain(secretSentinel);
  });

  it('requires preview flag in CLI mode and enforces fail-closed in next.config.js on Amplify preview only', () => {
    const noFlag = validateAmplifyPreviewEnv(
      { ...validPostBootstrap, AIDJOBS_AMPLIFY_PREVIEW: undefined },
      { requirePreviewFlag: true },
    );
    expect(noFlag.ok).toBe(false);
    expect(noFlag.issues).toContainEqual({
      name: 'AIDJOBS_AMPLIFY_PREVIEW',
      code: 'missing_preview_flag',
    });

    const keys = [
      'AIDJOBS_AMPLIFY_PREVIEW',
      'AMPLIFY_ENV',
      'AIDJOBS_AMPLIFY_PREVIEW_MODE',
      'NEXT_PUBLIC_API_URL',
      'NEXT_PUBLIC_SITE_URL',
      'AIDJOBS_AMPLIFY_VISIT_URL',
      'NEXT_PUBLIC_SITE_INDEXABLE',
      'AIDJOBS_EDGE_RATE_SECRET',
    ] as const;
    const saved = Object.fromEntries(keys.map((k) => [k, process.env[k]]));
    const restore = () => {
      for (const k of keys) {
        if (saved[k] === undefined) delete process.env[k];
        else process.env[k] = saved[k];
      }
    };

    try {
      // Stub CI env: next.config.js loads cleanly with SITE_URL unset
      for (const k of keys) delete process.env[k];
      process.env.NEXT_PUBLIC_API_URL = 'http://127.0.0.1:18080';
      expect(() => {
        jest.isolateModules(() => {
          require('../../next.config.js');
        });
      }).not.toThrow();

      // Amplify preview with missing SITE_URL / edge secret: next.config.js throws
      process.env.AIDJOBS_AMPLIFY_PREVIEW = 'true';
      expect(() => {
        jest.isolateModules(() => {
          require('../../next.config.js');
        });
      }).toThrow(/NEXT_PUBLIC_SITE_URL/);

      // Valid Amplify preview env: next.config.js loads cleanly
      Object.assign(process.env, validPostBootstrap);
      expect(() => {
        jest.isolateModules(() => {
          require('../../next.config.js');
        });
      }).not.toThrow();
    } finally {
      restore();
    }
  });
});

describe('T6-26 preview noindex and robots safety', () => {
  const prevIndexable = process.env.NEXT_PUBLIC_SITE_INDEXABLE;

  afterEach(() => {
    if (prevIndexable === undefined) delete process.env.NEXT_PUBLIC_SITE_INDEXABLE;
    else process.env.NEXT_PUBLIC_SITE_INDEXABLE = prevIndexable;
  });

  it('always emits noindex on Amplify preview hosts in middleware and disallows crawling when SITE_INDEXABLE is false', () => {
    const previewHost = 'preview-ab12--aidjobs-frontend.amplify.app';
    expect(mayIndexHost(previewHost, '/')).toBe(false);

    process.env.NEXT_PUBLIC_SITE_INDEXABLE = 'true';
    const req = new NextRequest(new URL('/', `https://${previewHost}`), {
      headers: { host: previewHost },
    });
    expect(middleware(req).headers.get('X-Robots-Tag')).toBe('noindex, nofollow');

    process.env.NEXT_PUBLIC_SITE_INDEXABLE = 'false';
    expect(robots()).toEqual({ rules: [{ userAgent: '*', disallow: '/' }] });
  });
});

describe('T6-26 preview-only sitemap anomaly suppression', () => {
  it('suppresses POST /api/sitemap/anomaly on Amplify preview without calling fetch', async () => {
    const fetchMock = jest.fn();
    const res = await alertSitemapZeroJobs({
      origin: 'https://api.aidjobs.co',
      reason: 'ready_zero',
      fetchImpl: fetchMock as unknown as typeof fetch,
      env: { AIDJOBS_AMPLIFY_PREVIEW: 'true' },
    });
    expect(fetchMock).not.toHaveBeenCalled();
    expect(res).toEqual({
      delivery: 'suppressed_preview',
      http_status: null,
      reason: 'ready_zero',
    });

    const res2 = await alertSitemapZeroJobs({
      origin: 'https://api.aidjobs.co',
      reason: 'ready_zero',
      fetchImpl: fetchMock as unknown as typeof fetch,
      env: { AMPLIFY_ENV: 'preview' },
    });
    expect(fetchMock).not.toHaveBeenCalled();
    expect(res2?.delivery).toBe('suppressed_preview');
  });

  it('keeps www / Vercel production anomaly POST unchanged', async () => {
    const calls: string[] = [];
    const fetchImpl: typeof fetch = async (input) => {
      calls.push(String(input));
      return new Response(
        JSON.stringify({
          status: 'ok',
          data: { delivery: 'sent', http_status: 200, reason: 'ready_zero' },
        }),
        { status: 200, headers: { 'content-type': 'application/json' } },
      );
    };
    const res = await alertSitemapZeroJobs({
      origin: 'https://api.aidjobs.co',
      reason: 'ready_zero',
      fetchImpl,
      env: { VERCEL: '1', NEXT_PUBLIC_SITE_INDEXABLE: 'true' },
    });
    expect(calls).toEqual(['https://api.aidjobs.co/api/sitemap/anomaly']);
    expect(res).toEqual({ delivery: 'sent', http_status: 200, reason: 'ready_zero' });
  });
});

describe('T6-26 inactive-by-default LG-1 hook', () => {
  it('is disabled by default with no baked UTC window and no env-var toggle', () => {
    expect(BAKED_LG1_US_WINDOW).toBeNull();
    expect(() =>
      maybeThrowPreviewLg1('country', 'us', {
        env: { AIDJOBS_AMPLIFY_PREVIEW: 'true' },
      }),
    ).not.toThrow();

    const source = fs.readFileSync(
      path.join(FRONTEND_ROOT, 'lib/site/previewLg1Hook.ts'),
      'utf8',
    );
    expect(source).not.toMatch(/LG1.*ENV|PROCESS\.ENV\.LG1/i);
  });

  it('throws only on Amplify preview /country/us inside an explicit absolute UTC window', () => {
    const window = {
      startUtc: '2026-12-22T12:00:00Z',
      endUtc: '2026-12-22T12:15:00Z',
    };
    const inside = Date.parse('2026-12-22T12:05:00Z');
    const before = Date.parse('2026-12-22T11:59:59Z');
    const atEnd = Date.parse('2026-12-22T12:15:00Z');

    expect(() =>
      maybeThrowPreviewLg1('country', 'us', {
        window,
        nowMs: inside,
        env: { AIDJOBS_AMPLIFY_PREVIEW: 'true' },
      }),
    ).toThrow(/LG-1/);

    // Outside window
    expect(() =>
      maybeThrowPreviewLg1('country', 'us', {
        window,
        nowMs: before,
        env: { AIDJOBS_AMPLIFY_PREVIEW: 'true' },
      }),
    ).not.toThrow();
    expect(() =>
      maybeThrowPreviewLg1('country', 'us', {
        window,
        nowMs: atEnd,
        env: { AIDJOBS_AMPLIFY_PREVIEW: 'true' },
      }),
    ).not.toThrow();

    // Non-preview (Vercel / www) never throws
    expect(() =>
      maybeThrowPreviewLg1('country', 'us', {
        window,
        nowMs: inside,
        env: { VERCEL: '1' },
      }),
    ).not.toThrow();

    // Other landing routes never throw
    expect(() =>
      maybeThrowPreviewLg1('country', 'gb', {
        window,
        nowMs: inside,
        env: { AIDJOBS_AMPLIFY_PREVIEW: 'true' },
      }),
    ).not.toThrow();
    expect(() =>
      maybeThrowPreviewLg1('state', 'us', {
        window,
        nowMs: inside,
        env: { AIDJOBS_AMPLIFY_PREVIEW: 'true' },
      }),
    ).not.toThrow();

    // Rejects non-UTC timestamps and inverted windows
    expect(
      isLg1WindowActive(
        { startUtc: '2026-12-22T12:00:00', endUtc: '2026-12-22T12:15:00' },
        inside,
      ),
    ).toBe(false);
    expect(
      isLg1WindowActive(
        { startUtc: '2026-12-22T12:15:00Z', endUtc: '2026-12-22T12:00:00Z' },
        inside,
      ),
    ).toBe(false);
  });
});

describe('T6-26 temporary expired-cookie fixture', () => {
  it('is disabled by default and returns 404 with no Set-Cookie even on Amplify preview', async () => {
    expect(PREVIEW_COOKIE_FIXTURE_ENABLED).toBe(false);

    const prevPreview = process.env.AIDJOBS_AMPLIFY_PREVIEW;
    process.env.AIDJOBS_AMPLIFY_PREVIEW = 'true';
    try {
      const req = new NextRequest(
        'https://preview-ab12--aidjobs-frontend.amplify.app/api/internal/preview-cookie-fixture',
      );
      const res = await previewCookieFixtureGet(req);
      expect(res.status).toBe(404);
      expect(res.headers.get('set-cookie')).toBeNull();
      expect(res.headers.get('cache-control')).toBe('private, no-store');
      expect(res.headers.get('x-robots-tag')).toBe('noindex, nofollow');
    } finally {
      if (prevPreview === undefined) delete process.env.AIDJOBS_AMPLIFY_PREVIEW;
      else process.env.AIDJOBS_AMPLIFY_PREVIEW = prevPreview;
    }
  });

  it('when explicitly enabled in a future preview prove, emits expired empty __Host-aidjobs_admin_session cookie over HTTPS on preview only', () => {
    const httpsReq = new NextRequest(
      'https://preview-ab12--aidjobs-frontend.amplify.app/api/internal/preview-cookie-fixture',
      { headers: { 'x-forwarded-proto': 'https' } },
    );

    // Still 404 on non-preview even if enabled
    const nonPreviewRes = handlePreviewCookieFixture(httpsReq, {
      enabled: true,
      env: { VERCEL: '1' },
    });
    expect(nonPreviewRes.status).toBe(404);
    expect(nonPreviewRes.headers.get('set-cookie')).toBeNull();

    // On Amplify preview over HTTPS: expired empty __Host cookie with exact attributes and no Domain
    const previewRes = handlePreviewCookieFixture(httpsReq, {
      enabled: true,
      env: { AIDJOBS_AMPLIFY_PREVIEW: 'true' },
    });
    expect(previewRes.status).toBe(200);
    expect(previewRes.headers.get('cache-control')).toBe('private, no-store');
    expect(previewRes.headers.get('x-robots-tag')).toBe('noindex, nofollow');

    const setCookie = previewRes.headers.get('set-cookie') ?? '';
    expect(setCookie).toMatch(/^__Host-aidjobs_admin_session=;/);
    expect(setCookie).toMatch(/;\s*Path=\//i);
    expect(setCookie).toMatch(/;\s*HttpOnly\b/i);
    expect(setCookie).toMatch(/;\s*Secure\b/i);
    expect(setCookie).toMatch(/;\s*SameSite=lax\b/i);
    expect(setCookie).toMatch(/;\s*Max-Age=0\b/i);
    expect(setCookie).toMatch(/;\s*Expires=Thu, 01 Jan 1970 00:00:00 GMT\b/i);
    expect(setCookie).not.toMatch(/;\s*Domain=/i);
  });
});

describe('T6-26 path-filtered GitHub Actions workflow', () => {
  const workflowPath = path.join(REPO_ROOT, '.github/workflows/deploy-amplify-frontend.yml');
  const yaml = fs.readFileSync(workflowPath, 'utf8');
  const paths = parseWorkflowPushPaths(yaml);

  it('keeps production Amplify deploy disabled and avoids [skip ci] and AMPLIFY_DIFF_DEPLOY', () => {
    expect(yaml).toContain('if: ${{ false }}');
    expect(yaml).not.toContain('[skip ci]');
    expect(yaml).not.toContain('AMPLIFY_DIFF_DEPLOY');
    expect(yaml).not.toContain('aws amplifygen3 deploy');
  });

  it('includes all required frontend and T6-26 deploy-helper paths', () => {
    expect(paths).toEqual(
      expect.arrayContaining([
        'apps/frontend/**',
        'packages/**',
        'package.json',
        'package-lock.json',
        'amplify.jsonc',
        '.amplifyignore',
        'scripts/amplify-env-check.mjs',
        '.github/workflows/deploy-amplify-frontend.yml',
      ]),
    );
  });

  it.each([
    'apps/frontend/app/(site)/page.tsx',
    'apps/frontend/lib/site/siteUrl.ts',
    'apps/frontend/next.config.js',
    'apps/frontend/package.json',
    'packages/shared/index.ts',
    'package.json',
    'package-lock.json',
    'amplify.jsonc',
    '.amplifyignore',
    'scripts/amplify-env-check.mjs',
    '.github/workflows/deploy-amplify-frontend.yml',
  ])('matches frontend/deploy path %s', (filePath) => {
    expect(matchesGitHubPaths(paths, filePath)).toBe(true);
  });

  it.each([
    'docs/architecture/progress-ledger.md',
    'docs/architecture/current-state.md',
    'README.md',
    'AGENTS.md',
    'apps/backend/main.py',
    'apps/backend/scripts/lightsail_deploy.sh',
    'infra/lightsail/Caddyfile',
    'infra/lightsail/aidjobs-backend.service',
    'tools/survey/run.py',
    'scripts/backup-aws-db.ps1',
    '.github/workflows/deploy-lightsail.yml',
    '.github/workflows/ci-backend.yml',
  ])('ignores non-frontend path %s', (filePath) => {
    expect(matchesGitHubPaths(paths, filePath)).toBe(false);
  });
});
