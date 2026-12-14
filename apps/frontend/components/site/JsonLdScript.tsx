import { jsonForScriptTag } from '@/lib/site/safeJson';

/**
 * A schema.org JSON-LD block. The only place structured data enters the HTML, so that the escape
 * in `jsonForScriptTag` cannot be forgotten (technical-debt plan, T8-01).
 */
export default function JsonLdScript({ data }: { data: unknown }) {
  return (
    <script
      type="application/ld+json"
      dangerouslySetInnerHTML={{ __html: jsonForScriptTag(data) }}
    />
  );
}
