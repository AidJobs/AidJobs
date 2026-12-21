#!/usr/bin/env node
/**
 * T6-26: Pre-build fail-closed environment gate invoked by root amplify.jsonc.
 *
 * Prints variable names and status codes only — NEVER prints secret or URL values.
 */
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const require = createRequire(import.meta.url);
const here = path.dirname(fileURLToPath(import.meta.url));
const {
  validateAmplifyPreviewEnv,
  formatAmplifyEnvIssues,
} = require(path.resolve(here, '../apps/frontend/lib/site/amplifyPreviewEnv.js'));

const CHECKED_NAMES = [
  'AIDJOBS_AMPLIFY_PREVIEW',
  'AIDJOBS_AMPLIFY_PREVIEW_MODE',
  'NEXT_PUBLIC_API_URL',
  'NEXT_PUBLIC_SITE_URL',
  'AIDJOBS_AMPLIFY_VISIT_URL',
  'NEXT_PUBLIC_SITE_INDEXABLE',
  'AIDJOBS_EDGE_RATE_SECRET',
];

export function runAmplifyEnvCheck(env = process.env, streams = { stdout: process.stdout, stderr: process.stderr }) {
  const result = validateAmplifyPreviewEnv(env, {
    requirePreviewFlag: true,
    checkServerSecrets: true,
  });

  if (!result.ok) {
    streams.stderr.write(`${formatAmplifyEnvIssues(result.issues)}\n`);
    return 1;
  }

  streams.stdout.write(
    `Amplify preview env check passed (mode=${result.mode}; checked=${CHECKED_NAMES.join(',')})\n`,
  );
  return 0;
}

const isDirectRun =
  process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url);

if (isDirectRun) {
  process.exit(runAmplifyEnvCheck());
}
