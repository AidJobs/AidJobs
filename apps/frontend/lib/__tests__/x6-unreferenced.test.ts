/**
 * @jest-environment node
 *
 * X-6: the old frontend helper and note stay deleted; the build inputs and the CI stub stay.
 */
import fs from 'node:fs';
import path from 'node:path';

const FRONTEND_ROOT = path.resolve(__dirname, '../..');
const REPO_ROOT = path.resolve(FRONTEND_ROOT, '../..');

describe('X-6 unreferenced frontend files', () => {
  it.each(['force-refresh.ps1', 'PHASE4_UI_UPDATES_COMPLETE.md'])('%s stays deleted', (file) => {
    expect(fs.existsSync(path.join(FRONTEND_ROOT, file))).toBe(false);
  });

  it.each(['package.json', 'scripts/ci-stub-backend.mjs'])('%s stays', (file) => {
    expect(fs.existsSync(path.join(FRONTEND_ROOT, file))).toBe(true);
  });

  it.each(['package.json', 'package-lock.json', 'amplify.jsonc', 'scripts/amplify-env-check.mjs'])(
    'root %s stays',
    (file) => {
      expect(fs.existsSync(path.join(REPO_ROOT, file))).toBe(true);
    },
  );
});
