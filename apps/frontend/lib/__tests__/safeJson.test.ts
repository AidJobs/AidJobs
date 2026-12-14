/**
 * @jest-environment node
 */
import fs from 'fs';
import path from 'path';
import { jsonForScriptTag } from '../site/safeJson';

const BREAKOUT = '</script><img src=x onerror=alert(1)>';

describe('jsonForScriptTag', () => {
  it('writes no raw <, > or & and no line-separator characters', () => {
    const out = jsonForScriptTag({
      a: BREAKOUT,
      b: ['<!--', '-->', 'AT&T', 'a\u2028b', 'c\u2029d'],
      '</script>': 1,
    });
    expect(out).not.toMatch(/[<>&\u2028\u2029]/);
    expect(out).toContain('\\u003c/script\\u003e');
  });

  it('is still valid JSON that parses back to the same value', () => {
    const value = {
      title: BREAKOUT,
      list: ['<b>x</b>', 'AT&T', 'line\u2028sep\u2029'],
      n: 3,
      nested: { ok: true, none: null },
    };
    expect(JSON.parse(jsonForScriptTag(value))).toEqual(value);
  });

  it('gives valid JSON for a value that JSON.stringify cannot write', () => {
    expect(JSON.parse(jsonForScriptTag(undefined))).toBeNull();
  });
});

/**
 * Guard for T8-01: HTML is written into the page with `dangerouslySetInnerHTML` in these files only,
 * and none of them may pass plain `JSON.stringify` output (ESLint also blocks the direct form).
 * A new use fails here, so a person must read this comment and add the file on purpose.
 */
describe('dangerouslySetInnerHTML allow-list', () => {
  const root = path.resolve(__dirname, '..', '..');
  const SKIP_DIRS = new Set(['node_modules', '.next', 'out', 'build', '__tests__']);
  const ALLOWED = new Set([
    'app/layout.tsx', // static boot script, no data
    'components/site/InitialJobsScript.tsx', // jsonForScriptTag
    'components/site/JsonLdScript.tsx', // jsonForScriptTag
  ]);

  function walk(dir: string, out: string[]): string[] {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      if (entry.isDirectory()) {
        if (!SKIP_DIRS.has(entry.name)) walk(path.join(dir, entry.name), out);
      } else if (/\.(tsx|jsx)$/.test(entry.name)) {
        out.push(path.join(dir, entry.name));
      }
    }
    return out;
  }

  const files = walk(root, []).map((f) => ({
    rel: path.relative(root, f).split(path.sep).join('/'),
    text: fs.readFileSync(f, 'utf8'),
  }));
  const users = files.filter((f) => /dangerouslySetInnerHTML\s*=/.test(f.text));

  it('finds the known uses (the scan is working)', () => {
    expect(users.map((f) => f.rel).sort()).toEqual([...ALLOWED].sort());
  });

  it.each(users.map((f) => [f.rel, f.text] as const))(
    '%s does not feed JSON.stringify into it',
    (_rel, text) => {
      // The exact JSX attribute, or a variable assigned from JSON.stringify and used as __html.
      expect(text).not.toMatch(/__html:\s*JSON\.stringify/);
      expect(text).not.toMatch(/const\s+(\w+)\s*=\s*JSON\.stringify\([^;]*;[\s\S]*__html:\s*\1\b/);
    },
  );

  it('the JSON components use the escaper', () => {
    for (const rel of ['components/site/InitialJobsScript.tsx', 'components/site/JsonLdScript.tsx']) {
      const file = files.find((f) => f.rel === rel);
      expect(file?.text).toContain('jsonForScriptTag(');
    }
  });
});
