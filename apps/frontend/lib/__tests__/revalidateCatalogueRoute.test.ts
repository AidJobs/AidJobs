/** @jest-environment node */

const revalidatePath = jest.fn();
const revalidateTag = jest.fn();

jest.mock('next/cache', () => ({
  revalidatePath: (...args: unknown[]) => revalidatePath(...args),
  revalidateTag: (...args: unknown[]) => revalidateTag(...args),
}));

import { POST } from '@/app/api/internal/revalidate-catalogue/route';
import { CATALOGUE_REVALIDATE_PATHS, MAX_TARGETED_LANDINGS } from '@/lib/site/revalidateTargets';

const SECRET = 'test-revalidate-secret-value';
const AUTH = { 'x-aidjobs-revalidate-secret': SECRET };
const FULL_TAGS = ['catalogue', 'catalogue-home', 'catalogue-sitemap', 'landings'];

function post(headers?: Record<string, string>, body?: string): Promise<Response> {
  return POST(
    new Request('http://localhost/api/internal/revalidate-catalogue', {
      method: 'POST',
      headers,
      body,
    }),
  );
}

function postTargets(targets: unknown): Promise<Response> {
  return post({ ...AUTH, 'content-type': 'application/json' }, JSON.stringify(targets));
}

function targeted(landings: unknown[], home = false, sitemap = false) {
  return { schema: 1, scope: 'targeted', landings, home, sitemap };
}

const tags = () => revalidateTag.mock.calls.map((call) => call[0]);
const paths = () => revalidatePath.mock.calls.map((call) => call[0]);

function expectFullRefresh(): void {
  expect(tags()).toEqual(FULL_TAGS);
  for (const call of revalidateTag.mock.calls) expect(call[1]).toBe('max');
  expect(paths()).toEqual([...CATALOGUE_REVALIDATE_PATHS]);
  for (const call of revalidatePath.mock.calls) {
    expect(call[1]).toBeUndefined();
    expect(String(call[0])).not.toMatch(/^\/jobs\//);
  }
  expect(revalidatePath).not.toHaveBeenCalledWith('/', 'layout');
}

describe('POST /api/internal/revalidate-catalogue', () => {
  const previous = process.env.AIDJOBS_REVALIDATE_SECRET;

  beforeEach(() => {
    revalidatePath.mockReset();
    revalidateTag.mockReset();
    process.env.AIDJOBS_REVALIDATE_SECRET = SECRET;
  });

  afterEach(() => {
    if (previous === undefined) delete process.env.AIDJOBS_REVALIDATE_SECRET;
    else process.env.AIDJOBS_REVALIDATE_SECRET = previous;
  });

  it('answers 401 without a secret header', async () => {
    const res = await post();
    expect(res.status).toBe(401);
    expect(revalidateTag).not.toHaveBeenCalled();
    expect(revalidatePath).not.toHaveBeenCalled();
  });

  it('answers 401 when the server secret is unset', async () => {
    delete process.env.AIDJOBS_REVALIDATE_SECRET;
    const res = await post(AUTH);
    expect(res.status).toBe(401);
    expect(revalidateTag).not.toHaveBeenCalled();
  });

  it('answers 401 for a wrong secret', async () => {
    const res = await post({ 'x-aidjobs-revalidate-secret': 'nope' });
    expect(res.status).toBe(401);
    expect(revalidateTag).not.toHaveBeenCalled();
  });

  it('answers 401 when the secret is only in the body: the header stays the one credential', async () => {
    const res = await post(
      { 'content-type': 'application/json' },
      JSON.stringify({ ...targeted(['/country/ke']), secret: SECRET }),
    );
    expect(res.status).toBe(401);
    expect(revalidateTag).not.toHaveBeenCalled();
    expect(revalidatePath).not.toHaveBeenCalled();
  });

  it('refreshes the whole catalogue for a request without a body (a backend from before R-2)', async () => {
    const res = await post(AUTH);
    expect(res.status).toBe(200);
    expectFullRefresh();
    const body = (await res.json()) as { ok: boolean; scope: string; paths: string[] };
    expect(body.ok).toBe(true);
    expect(body.scope).toBe('full');
    expect(body.paths).toEqual([...CATALOGUE_REVALIDATE_PATHS]);
  });

  it('refreshes the whole catalogue when the backend asks for it', async () => {
    const res = await postTargets({ schema: 1, scope: 'full', reason: 'first catalogue' });
    expect(res.status).toBe(200);
    expectFullRefresh();
    expect(((await res.json()) as { reason: string }).reason).toBe('first catalogue');
  });

  it('revalidates a changed landing by its own tag and nothing else', async () => {
    const res = await postTargets(targeted(['/country/ke']));
    expect(res.status).toBe(200);
    expect(revalidateTag).toHaveBeenCalledTimes(1);
    expect(revalidateTag).toHaveBeenCalledWith('landing:/country/ke', 'max');
    expect(revalidatePath).not.toHaveBeenCalled();
  });

  it('leaves unchanged landings, the catalogue-wide tags, home and sitemaps alone', async () => {
    await postTargets(targeted(['/hubs/un', '/org/acme-relief']));
    expect(tags()).toEqual(['landing:/hubs/un', 'landing:/org/acme-relief']);
    for (const tag of ['landing:/country/ke', ...FULL_TAGS]) {
      expect(tags()).not.toContain(tag);
    }
    expect(paths()).toEqual([]);
  });

  it('revalidates home only when home changed', async () => {
    await postTargets(targeted([], true, false));
    expect(tags()).toEqual(['catalogue-home']);
    expect(paths()).toEqual(['/', '/about']);
  });

  it('revalidates the sitemaps only when they changed', async () => {
    await postTargets(targeted([], false, true));
    expect(tags()).toEqual(['catalogue-sitemap']);
    expect(paths()).toEqual(['/sitemap.xml', '/sitemap-index.xml']);
  });

  it('combines landings, home and sitemaps', async () => {
    const res = await postTargets(targeted(['/state/ny', '/STATE/NY', '/role/driver'], true, true));
    expect(tags()).toEqual(['landing:/state/ny', 'landing:/role/driver', 'catalogue-home', 'catalogue-sitemap']);
    expect(paths()).toEqual(['/', '/about', '/sitemap.xml', '/sitemap-index.xml']);
    const body = (await res.json()) as { scope: string; landings: number };
    expect(body).toMatchObject({ ok: true, scope: 'targeted', landings: 2 });
  });

  it('refreshes nothing when nothing the website shows changed', async () => {
    const res = await postTargets(targeted([], false, false));
    expect(res.status).toBe(200);
    expect(revalidateTag).not.toHaveBeenCalled();
    expect(revalidatePath).not.toHaveBeenCalled();
  });

  it.each([
    ['not JSON', 'not json'],
    ['an array', '[]'],
    ['another schema (a newer backend)', JSON.stringify({ ...targeted(['/country/ke']), schema: 2 })],
    ['no schema', JSON.stringify({ scope: 'targeted', landings: [], home: false, sitemap: false })],
    ['an unknown scope', JSON.stringify({ ...targeted([]), scope: 'some' })],
    ['landings not a list', JSON.stringify({ ...targeted([]), landings: '/country/ke' })],
    ['home not a boolean', JSON.stringify({ ...targeted([]), home: 'yes' })],
    ['a missing sitemap flag', JSON.stringify({ schema: 1, scope: 'targeted', landings: [], home: true })],
    ['a job leaf path', JSON.stringify(targeted(['/jobs/driver-123']))],
    ['the layout path', JSON.stringify(targeted(['/']))],
    ['a path with a query', JSON.stringify(targeted(['/country/ke?x=1']))],
    ['a non-string path', JSON.stringify(targeted([42]))],
    ['too many landings', JSON.stringify(targeted(Array.from({ length: MAX_TARGETED_LANDINGS + 1 }, (_, i) => `/org/o${i}`)))],
  ])('falls back to the whole catalogue for %s', async (_label, body) => {
    const res = await post({ ...AUTH, 'content-type': 'application/json' }, body);
    expect(res.status).toBe(200);
    expectFullRefresh();
    expect(((await res.json()) as { scope: string }).scope).toBe('full');
  });
});
