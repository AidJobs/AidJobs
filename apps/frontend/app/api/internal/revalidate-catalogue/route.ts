import { createHash, timingSafeEqual } from 'crypto';
import { revalidatePath, revalidateTag } from 'next/cache';
import { fullPlan, planFromBody, type RevalidatePlan } from '@/lib/site/revalidateTargets';

export const dynamic = 'force-dynamic';

const SECRET_HEADER = 'x-aidjobs-revalidate-secret';

function secretsMatch(provided: string, expected: string): boolean {
  const a = createHash('sha256').update(provided).digest();
  const b = createHash('sha256').update(expected).digest();
  return timingSafeEqual(a, b);
}

function unauthorized(): Response {
  return new Response('unauthorized', {
    status: 401,
    headers: { 'Cache-Control': 'private, no-store' },
  });
}

export async function POST(request: Request): Promise<Response> {
  const expected = (process.env.AIDJOBS_REVALIDATE_SECRET ?? '').trim();
  const provided = (request.headers.get(SECRET_HEADER) ?? '').trim();
  if (!expected || !provided || !secretsMatch(provided, expected)) {
    return unauthorized();
  }

  let plan: RevalidatePlan;
  try {
    plan = planFromBody(await request.text());
  } catch {
    plan = fullPlan('targets unreadable');
  }
  for (const tag of plan.tags) {
    revalidateTag(tag, 'max');
  }
  for (const path of plan.paths) {
    revalidatePath(path);
  }

  return Response.json(
    { ok: true, ...plan },
    { headers: { 'Cache-Control': 'private, no-store' } },
  );
}
