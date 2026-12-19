/** @jest-environment node */

const revalidatePath = jest.fn();
const revalidateTag = jest.fn();

jest.mock('next/cache', () => ({
  revalidatePath: (...args: unknown[]) => revalidatePath(...args),
  revalidateTag: (...args: unknown[]) => revalidateTag(...args),
}));

import { CATALOGUE_REVALIDATE_PATHS, POST } from '@/app/api/internal/revalidate-catalogue/route';

const SECRET = 'test-revalidate-secret-value';

function post(headers?: Record<string, string>): Promise<Response> {
  return POST(
    new Request('http://localhost/api/internal/revalidate-catalogue', {
      method: 'POST',
      headers,
    }),
  );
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
    const res = await post({ 'x-aidjobs-revalidate-secret': SECRET });
    expect(res.status).toBe(401);
    expect(revalidateTag).not.toHaveBeenCalled();
  });

  it('answers 401 for a wrong secret', async () => {
    const res = await post({ 'x-aidjobs-revalidate-secret': 'nope' });
    expect(res.status).toBe(401);
    expect(revalidateTag).not.toHaveBeenCalled();
  });

  it('revalidates the catalogue tag and catalogue paths, never layout or job leaves', async () => {
    const res = await post({ 'x-aidjobs-revalidate-secret': SECRET });
    expect(res.status).toBe(200);
    expect(revalidateTag).toHaveBeenCalledWith('catalogue', 'max');
    expect(revalidatePath.mock.calls.map((call) => call[0])).toEqual([...CATALOGUE_REVALIDATE_PATHS]);
    for (const call of revalidatePath.mock.calls) {
      expect(call[1]).toBeUndefined();
      expect(String(call[0])).not.toMatch(/^\/jobs\//);
    }
    expect(revalidatePath).not.toHaveBeenCalledWith('/', 'layout');
    const body = (await res.json()) as { ok: boolean; paths: string[] };
    expect(body.ok).toBe(true);
    expect(body.paths).toEqual([...CATALOGUE_REVALIDATE_PATHS]);
  });
});
