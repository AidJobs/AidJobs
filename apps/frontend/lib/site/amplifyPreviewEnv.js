/**
 * T6-26: Amplify Gen 3 preview-only environment validation.
 *
 * Strictly gated so stub CI (NEXT_PUBLIC_API_URL=http://127.0.0.1:18080,
 * NEXT_PUBLIC_SITE_URL unset) and current Vercel production/preview builds
 * stay completely unchanged.
 *
 * Security rule: NEVER include any environment variable value in error messages
 * or logs — report variable names and rule codes only.
 */

const BOOTSTRAP_PLACEHOLDER_SITE_URL = 'https://preview-bootstrap.invalid';

const FORBIDDEN_PREVIEW_HOSTS = new Set([
  'www.aidjobs.co',
  'aidjobs.co',
  'aid-jobs-frontend.vercel.app',
  'localhost',
  '127.0.0.1',
  '0.0.0.0',
  '::1',
  '[::1]',
]);

const LOOPBACK_HOSTS = new Set([
  'localhost',
  '127.0.0.1',
  '0.0.0.0',
  '::1',
  '[::1]',
]);

function trimEnv(env, name) {
  const raw = env && typeof env[name] === 'string' ? env[name].trim() : '';
  return raw;
}

/**
 * Returns true only on an AWS Amplify Gen 3 preview build/runtime.
 * Stub CI, local dev, and Vercel leave these unset.
 */
function isAmplifyPreviewEnv(env = process.env) {
  if (!env) return false;
  if (trimEnv(env, 'AIDJOBS_AMPLIFY_PREVIEW').toLowerCase() === 'true') return true;
  if (trimEnv(env, 'AMPLIFY_ENV').toLowerCase() === 'preview') return true;
  return false;
}

function parseStrictHttpsOrigin(raw) {
  if (!raw) return null;
  let parsed;
  try {
    parsed = new URL(raw);
  } catch {
    return null;
  }
  if (parsed.protocol !== 'https:') return null;
  if (parsed.username || parsed.password || parsed.port) return null;
  if (parsed.search || parsed.hash) return null;
  if (parsed.pathname !== '/' && parsed.pathname !== '') return null;
  const host = parsed.hostname.toLowerCase();
  if (!host) return null;
  return { origin: `https://${host}`, host };
}

function isForbiddenPreviewSiteHost(host) {
  const h = host.toLowerCase();
  if (FORBIDDEN_PREVIEW_HOSTS.has(h)) return true;
  if (h.endsWith('.vercel.app')) return true;
  if (h.endsWith('.localhost')) return true;
  return false;
}

function isAmplifyHostedDomain(host) {
  const h = host.toLowerCase();
  return h.endsWith('.amplify.app') && h.length > '.amplify.app'.length;
}

function isLoopbackOrInvalidApiHost(host) {
  const h = host.toLowerCase();
  if (LOOPBACK_HOSTS.has(h)) return true;
  if (h.endsWith('.localhost') || h.endsWith('.local') || h.endsWith('.invalid')) return true;
  return false;
}

function validatePreviewApiUrl(env = process.env) {
  const raw = trimEnv(env, 'NEXT_PUBLIC_API_URL');
  if (!raw) {
    return { ok: false, issue: { name: 'NEXT_PUBLIC_API_URL', code: 'missing' } };
  }
  let parsed;
  try {
    parsed = new URL(raw);
  } catch {
    return { ok: false, issue: { name: 'NEXT_PUBLIC_API_URL', code: 'invalid_url' } };
  }
  if (parsed.protocol !== 'https:' || parsed.username || parsed.password) {
    return { ok: false, issue: { name: 'NEXT_PUBLIC_API_URL', code: 'invalid_url' } };
  }
  if (isLoopbackOrInvalidApiHost(parsed.hostname)) {
    return { ok: false, issue: { name: 'NEXT_PUBLIC_API_URL', code: 'forbidden_host' } };
  }
  const normalized = raw.replace(/\/api\/?$/, '').replace(/\/+$/, '');
  return { ok: true, value: normalized };
}

function resolvePreviewMode(env = process.env) {
  const raw = trimEnv(env, 'AIDJOBS_AMPLIFY_PREVIEW_MODE').toLowerCase();
  if (!raw || raw === 'post-bootstrap') return { ok: true, mode: 'post-bootstrap' };
  if (raw === 'bootstrap') return { ok: true, mode: 'bootstrap' };
  return {
    ok: false,
    issue: { name: 'AIDJOBS_AMPLIFY_PREVIEW_MODE', code: 'invalid_mode' },
  };
}

function validatePreviewSiteUrl(env = process.env) {
  const issues = [];
  const modeResult = resolvePreviewMode(env);
  if (!modeResult.ok) {
    issues.push(modeResult.issue);
  }
  const mode = modeResult.ok ? modeResult.mode : 'post-bootstrap';

  const rawSite = trimEnv(env, 'NEXT_PUBLIC_SITE_URL');
  if (!rawSite) {
    issues.push({ name: 'NEXT_PUBLIC_SITE_URL', code: 'missing' });
    return { ok: false, issues };
  }

  const parsedSite = parseStrictHttpsOrigin(rawSite);
  if (!parsedSite) {
    issues.push({ name: 'NEXT_PUBLIC_SITE_URL', code: 'invalid_url' });
    return { ok: false, issues };
  }

  if (isForbiddenPreviewSiteHost(parsedSite.host)) {
    issues.push({ name: 'NEXT_PUBLIC_SITE_URL', code: 'forbidden_host' });
    return { ok: false, issues };
  }

  if (mode === 'bootstrap') {
    const isBootstrapPlaceholder = parsedSite.origin === BOOTSTRAP_PLACEHOLDER_SITE_URL;
    if (!isBootstrapPlaceholder && !isAmplifyHostedDomain(parsedSite.host)) {
      issues.push({ name: 'NEXT_PUBLIC_SITE_URL', code: 'invalid_preview_host' });
      return { ok: false, issues };
    }
    return issues.length === 0 ? { ok: true, value: parsedSite.origin, issues } : { ok: false, issues };
  }

  // Post-bootstrap mode: placeholder is forbidden and exact Amplify Visit URL is required.
  if (parsedSite.origin === BOOTSTRAP_PLACEHOLDER_SITE_URL || parsedSite.host.endsWith('.invalid')) {
    issues.push({ name: 'NEXT_PUBLIC_SITE_URL', code: 'placeholder_not_allowed' });
  } else if (!isAmplifyHostedDomain(parsedSite.host)) {
    issues.push({ name: 'NEXT_PUBLIC_SITE_URL', code: 'invalid_preview_host' });
  }

  const rawVisit = trimEnv(env, 'AIDJOBS_AMPLIFY_VISIT_URL');
  if (!rawVisit) {
    issues.push({ name: 'AIDJOBS_AMPLIFY_VISIT_URL', code: 'missing' });
  } else {
    const parsedVisit = parseStrictHttpsOrigin(rawVisit);
    if (
      !parsedVisit ||
      isForbiddenPreviewSiteHost(parsedVisit.host) ||
      !isAmplifyHostedDomain(parsedVisit.host)
    ) {
      issues.push({ name: 'AIDJOBS_AMPLIFY_VISIT_URL', code: 'invalid_visit_url' });
    } else if (parsedSite.origin !== parsedVisit.origin) {
      issues.push({ name: 'NEXT_PUBLIC_SITE_URL', code: 'visit_url_mismatch' });
    }
  }

  return issues.length === 0 ? { ok: true, value: parsedSite.origin, issues } : { ok: false, issues };
}

/**
 * Full Amplify preview fail-closed validation.
 * Returns { ok, mode, issues } where every issue contains ONLY { name, code } (never values).
 */
function validateAmplifyPreviewEnv(env = process.env, options = {}) {
  const requirePreviewFlag = options.requirePreviewFlag === true;
  const checkServerSecrets = options.checkServerSecrets !== false;
  const issues = [];

  if (requirePreviewFlag && !isAmplifyPreviewEnv(env)) {
    issues.push({ name: 'AIDJOBS_AMPLIFY_PREVIEW', code: 'missing_preview_flag' });
  }

  const apiCheck = validatePreviewApiUrl(env);
  if (!apiCheck.ok) {
    issues.push(apiCheck.issue);
  }

  const siteCheck = validatePreviewSiteUrl(env);
  if (!siteCheck.ok) {
    issues.push(...siteCheck.issues);
  }

  const indexableRaw = trimEnv(env, 'NEXT_PUBLIC_SITE_INDEXABLE').toLowerCase();
  if (indexableRaw !== '' && indexableRaw !== 'false') {
    issues.push({ name: 'NEXT_PUBLIC_SITE_INDEXABLE', code: 'must_not_be_true' });
  }

  if (checkServerSecrets) {
    const edgeSecret = trimEnv(env, 'AIDJOBS_EDGE_RATE_SECRET');
    if (!edgeSecret) {
      issues.push({ name: 'AIDJOBS_EDGE_RATE_SECRET', code: 'missing' });
    }
  }

  const modeResult = resolvePreviewMode(env);
  return {
    ok: issues.length === 0,
    mode: modeResult.ok ? modeResult.mode : 'invalid',
    issues,
  };
}

/** Format validation failures with variable names and rule codes only (never values). */
function formatAmplifyEnvIssues(issues) {
  return `Amplify preview env check failed: ${issues.map((i) => `${i.name} (${i.code})`).join('; ')}`;
}

function assertAmplifyPreviewEnv(env = process.env, options = {}) {
  const result = validateAmplifyPreviewEnv(env, options);
  if (!result.ok) {
    throw new Error(formatAmplifyEnvIssues(result.issues));
  }
  return result;
}

module.exports = {
  BOOTSTRAP_PLACEHOLDER_SITE_URL,
  isAmplifyPreviewEnv,
  validatePreviewApiUrl,
  validatePreviewSiteUrl,
  validateAmplifyPreviewEnv,
  formatAmplifyEnvIssues,
  assertAmplifyPreviewEnv,
};
