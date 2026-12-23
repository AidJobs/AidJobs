/**
 * T6-26: Amplify Gen 3 environment validation, for preview and for production (www).
 *
 * Each environment opts in with its own flag, so stub CI (NEXT_PUBLIC_API_URL=
 * http://127.0.0.1:18080, NEXT_PUBLIC_SITE_URL unset), local dev and Vercel builds
 * stay completely unchanged.
 *
 * Security rule: NEVER include any environment variable value in error messages
 * or logs — report variable names and rule codes only.
 */

const BOOTSTRAP_PLACEHOLDER_SITE_URL = 'https://preview-bootstrap.invalid';
const PREVIEW_API_ORIGIN = 'https://api.aidjobs.co';
const PRODUCTION_SITE_URL = 'https://www.aidjobs.co';
// The stable preview Visit URL, not an individual deployment or the production app.
const PREVIEW_VISIT_URL = /^https:\/\/(?=[a-z0-9-]{1,63}\.)preview-[a-z0-9]+--[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.amplify\.app$/;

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

/** Returns true only on the AWS Amplify Gen 3 production build/runtime that serves www. */
function isAmplifyProductionEnv(env = process.env) {
  return trimEnv(env, 'AIDJOBS_AMPLIFY_PRODUCTION').toLowerCase() === 'true';
}

/** Either Amplify environment. */
function isAmplifyEnv(env = process.env) {
  return isAmplifyPreviewEnv(env) || isAmplifyProductionEnv(env);
}

function validatePreviewApiUrl(env = process.env) {
  // Compare before URL parsing can erase explicit ports, dot segments or empty delimiters.
  if (env.NEXT_PUBLIC_API_URL !== PREVIEW_API_ORIGIN) {
    const code = trimEnv(env, 'NEXT_PUBLIC_API_URL') ? 'invalid_origin' : 'missing';
    return { ok: false, issue: { name: 'NEXT_PUBLIC_API_URL', code } };
  }
  return { ok: true, value: PREVIEW_API_ORIGIN };
}

function requirePreviewApiOrigin(env = process.env) {
  const check = validatePreviewApiUrl(env);
  if (!check.ok) throw new Error(formatAmplifyEnvIssues([check.issue]));
  return check.value;
}

function resolvePreviewMode(env = process.env) {
  const raw = env.AIDJOBS_AMPLIFY_PREVIEW_MODE;
  if (raw === undefined || raw === 'post-bootstrap') return { ok: true, mode: 'post-bootstrap' };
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

  const rawSite = env.NEXT_PUBLIC_SITE_URL;
  if (!trimEnv(env, 'NEXT_PUBLIC_SITE_URL')) {
    issues.push({ name: 'NEXT_PUBLIC_SITE_URL', code: 'missing' });
  } else if (mode === 'bootstrap') {
    if (rawSite !== BOOTSTRAP_PLACEHOLDER_SITE_URL) {
      issues.push({ name: 'NEXT_PUBLIC_SITE_URL', code: 'bootstrap_placeholder_required' });
    }
  } else if (rawSite === BOOTSTRAP_PLACEHOLDER_SITE_URL) {
    issues.push({ name: 'NEXT_PUBLIC_SITE_URL', code: 'placeholder_not_allowed' });
  } else if (!PREVIEW_VISIT_URL.test(rawSite)) {
    issues.push({ name: 'NEXT_PUBLIC_SITE_URL', code: 'invalid_preview_host' });
  }

  // Independently configured from the Visit line, never derived from the public site setting.
  if (mode === 'post-bootstrap') {
    const visit = env.AIDJOBS_AMPLIFY_VISIT_URL;
    if (!trimEnv(env, 'AIDJOBS_AMPLIFY_VISIT_URL')) {
      issues.push({ name: 'AIDJOBS_AMPLIFY_VISIT_URL', code: 'missing' });
    } else if (!PREVIEW_VISIT_URL.test(visit)) {
      issues.push({ name: 'AIDJOBS_AMPLIFY_VISIT_URL', code: 'invalid_visit_url' });
    } else if (rawSite !== visit && issues.length === 0) {
      issues.push({ name: 'NEXT_PUBLIC_SITE_URL', code: 'visit_url_mismatch' });
    }
  }

  return issues.length === 0 ? { ok: true, value: rawSite, issues } : { ok: false, issues };
}

/**
 * Full Amplify preview fail-closed validation.
 * Returns { ok, mode, issues } where every issue contains ONLY { name, code } (never values).
 */
function validateAmplifyPreviewEnv(env = process.env, options = {}) {
  const requirePreviewFlag = options.requirePreviewFlag === true;
  const issues = [];

  if (requirePreviewFlag && !isAmplifyPreviewEnv(env)) {
    issues.push({ name: 'AIDJOBS_AMPLIFY_PREVIEW', code: 'missing_preview_flag' });
  }
  if (env.AMPLIFY_ENV !== undefined && env.AMPLIFY_ENV !== 'preview') {
    issues.push({ name: 'AMPLIFY_ENV', code: 'not_preview' });
  }
  if (env.AIDJOBS_AMPLIFY_PREVIEW !== undefined && env.AIDJOBS_AMPLIFY_PREVIEW !== 'true') {
    issues.push({ name: 'AIDJOBS_AMPLIFY_PREVIEW', code: 'invalid_preview_flag' });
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

  issues.push(...validateServerSecrets(env));

  const modeResult = resolvePreviewMode(env);
  return {
    ok: issues.length === 0,
    mode: modeResult.ok ? modeResult.mode : 'invalid',
    issues,
  };
}

/** Both server secrets are required, and one must never double as the other. */
function validateServerSecrets(env) {
  const issues = [];
  const edge = trimEnv(env, 'AIDJOBS_EDGE_RATE_SECRET');
  const revalidate = trimEnv(env, 'AIDJOBS_REVALIDATE_SECRET');
  if (!edge) issues.push({ name: 'AIDJOBS_EDGE_RATE_SECRET', code: 'missing' });
  if (!revalidate) {
    issues.push({ name: 'AIDJOBS_REVALIDATE_SECRET', code: 'missing' });
  } else if (revalidate === edge) {
    issues.push({ name: 'AIDJOBS_REVALIDATE_SECRET', code: 'must_be_distinct' });
  }
  return issues;
}

const PREVIEW_ONLY_NAMES = [
  'AIDJOBS_AMPLIFY_PREVIEW',
  'AIDJOBS_AMPLIFY_PREVIEW_MODE',
  'AIDJOBS_AMPLIFY_VISIT_URL',
];

/**
 * Full Amplify production fail-closed validation: www canonical, live API, indexing on.
 * A preview setting copied into production is refused rather than ignored.
 */
function validateAmplifyProductionEnv(env = process.env) {
  const issues = [];
  if (env.AIDJOBS_AMPLIFY_PRODUCTION !== 'true') {
    issues.push({ name: 'AIDJOBS_AMPLIFY_PRODUCTION', code: 'invalid_production_flag' });
  }
  for (const name of PREVIEW_ONLY_NAMES) {
    if (env[name] !== undefined) issues.push({ name, code: 'preview_setting_in_production' });
  }
  if (env.AMPLIFY_ENV !== undefined && env.AMPLIFY_ENV !== 'production') {
    issues.push({ name: 'AMPLIFY_ENV', code: 'not_production' });
  }
  const apiCheck = validatePreviewApiUrl(env);
  if (!apiCheck.ok) issues.push(apiCheck.issue);
  if (env.NEXT_PUBLIC_SITE_URL !== PRODUCTION_SITE_URL) {
    const code = trimEnv(env, 'NEXT_PUBLIC_SITE_URL') ? 'must_be_canonical_www' : 'missing';
    issues.push({ name: 'NEXT_PUBLIC_SITE_URL', code });
  }
  if (env.NEXT_PUBLIC_SITE_INDEXABLE !== 'true') {
    issues.push({ name: 'NEXT_PUBLIC_SITE_INDEXABLE', code: 'must_be_true' });
  }
  issues.push(...validateServerSecrets(env));
  return { ok: issues.length === 0, mode: issues.length === 0 ? 'production' : 'invalid', issues };
}

/**
 * The check for whichever Amplify environment is running. The production flag wins, so
 * settings that claim to be both fail as production.
 */
function validateAmplifyEnv(env = process.env, options = {}) {
  return isAmplifyProductionEnv(env)
    ? validateAmplifyProductionEnv(env)
    : validateAmplifyPreviewEnv(env, options);
}

/** Format validation failures with variable names and rule codes only (never values). */
function formatAmplifyEnvIssues(issues) {
  return `Amplify env check failed: ${issues.map((i) => `${i.name} (${i.code})`).join('; ')}`;
}

function assertAmplifyPreviewEnv(env = process.env, options = {}) {
  const result = validateAmplifyPreviewEnv(env, options);
  if (!result.ok) {
    throw new Error(formatAmplifyEnvIssues(result.issues));
  }
  return result;
}

function assertAmplifyEnv(env = process.env) {
  const result = validateAmplifyEnv(env);
  if (!result.ok) {
    throw new Error(formatAmplifyEnvIssues(result.issues));
  }
  return result;
}

module.exports = {
  BOOTSTRAP_PLACEHOLDER_SITE_URL,
  isAmplifyPreviewEnv,
  validatePreviewApiUrl,
  requirePreviewApiOrigin,
  validatePreviewSiteUrl,
  validateAmplifyPreviewEnv,
  formatAmplifyEnvIssues,
  assertAmplifyPreviewEnv,
  isAmplifyProductionEnv,
  isAmplifyEnv,
  validateAmplifyProductionEnv,
  validateAmplifyEnv,
  assertAmplifyEnv,
};
