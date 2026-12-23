import { defineConfig, globalIgnores } from 'eslint/config';
import nextVitals from 'eslint-config-next/core-web-vitals';

export default defineConfig([
  ...nextVitals,
  {
    // New in eslint-config-next 16; each has existing findings, recorded in the progress ledger.
    // Warnings until they are reviewed; CI fails if the number of warnings grows.
    rules: {
      'react-hooks/set-state-in-effect': 'warn',
      'react-hooks/static-components': 'warn',
      'react-hooks/purity': 'warn',
      'react-hooks/immutability': 'warn',
    },
  },
  {
    // Technical-debt plan, T8-01: JSON written into a page with plain JSON.stringify can end its
    // <script> early when employer text contains "</script>". Use jsonForScriptTag
    // (lib/site/safeJson.ts) or the JsonLdScript component. An error, so it adds no warnings.
    rules: {
      'no-restricted-syntax': [
        'error',
        {
          selector:
            "JSXAttribute[name.name='dangerouslySetInnerHTML'] CallExpression[callee.object.name='JSON'][callee.property.name='stringify']",
          message:
            'Do not put JSON.stringify output into dangerouslySetInnerHTML: "</script>" in the data would break out of the script. Use jsonForScriptTag from lib/site/safeJson.ts or the JsonLdScript component.',
        },
      ],
    },
  },
  globalIgnores(['.next/**', '.amplify/**', 'out/**', 'build/**', 'next-env.d.ts']),
]);
