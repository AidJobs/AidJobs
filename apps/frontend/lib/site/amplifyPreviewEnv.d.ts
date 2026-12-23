export declare const BOOTSTRAP_PLACEHOLDER_SITE_URL: 'https://preview-bootstrap.invalid';

export type AmplifyEnvIssue = {
  name: string;
  code: string;
};

export type AmplifyEnvValidationResult = {
  ok: boolean;
  mode: 'bootstrap' | 'post-bootstrap' | 'production' | 'invalid';
  issues: AmplifyEnvIssue[];
};

export type AmplifyEnvValidationOptions = {
  requirePreviewFlag?: boolean;
};

export declare function isAmplifyPreviewEnv(env?: NodeJS.ProcessEnv): boolean;

export declare function validatePreviewApiUrl(
  env?: NodeJS.ProcessEnv,
): { ok: true; value: string } | { ok: false; issue: AmplifyEnvIssue };

export declare function requirePreviewApiOrigin(env?: NodeJS.ProcessEnv): string;

export declare function validatePreviewSiteUrl(
  env?: NodeJS.ProcessEnv,
): { ok: true; value: string; issues: AmplifyEnvIssue[] } | { ok: false; issues: AmplifyEnvIssue[] };

export declare function validateAmplifyPreviewEnv(
  env?: NodeJS.ProcessEnv,
  options?: AmplifyEnvValidationOptions,
): AmplifyEnvValidationResult;

export declare function formatAmplifyEnvIssues(issues: AmplifyEnvIssue[]): string;

export declare function assertAmplifyPreviewEnv(
  env?: NodeJS.ProcessEnv,
  options?: AmplifyEnvValidationOptions,
): AmplifyEnvValidationResult;

export declare function isAmplifyProductionEnv(env?: NodeJS.ProcessEnv): boolean;

export declare function isAmplifyEnv(env?: NodeJS.ProcessEnv): boolean;

export declare function validateAmplifyProductionEnv(env?: NodeJS.ProcessEnv): AmplifyEnvValidationResult;

export declare function validateAmplifyEnv(
  env?: NodeJS.ProcessEnv,
  options?: AmplifyEnvValidationOptions,
): AmplifyEnvValidationResult;

export declare function assertAmplifyEnv(env?: NodeJS.ProcessEnv): AmplifyEnvValidationResult;
