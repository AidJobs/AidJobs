'use client';

import Link from 'next/link';
import Tip from '../../_components/Tip';
import { OrgMark } from '../../_components/PublicDemo';
import { DEMO_AS_OF_SHORT, RUNS } from '../../_lib/adminData';

const STATUS_TONE: Record<string, 'sage' | 'amber' | 'red' | undefined> = {
  ok: 'sage',
  warn: 'amber',
  partial: 'amber',
  failed: 'red',
};

export default function DemoAdminCrawls() {
  return (
    <div className="mx-auto flex max-w-[1280px] flex-col gap-5 px-4 pb-24 pt-6 lg:px-8 lg:pb-8">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="dj-display" style={{ margin: 0 }}>
            Crawls
          </h1>
          <p className="dj-muted" style={{ margin: 0 }}>
            Sample ledger runs · demo {DEMO_AS_OF_SHORT}. Open a row for crawl review.
          </p>
        </div>
        <span className="dj-chip">{RUNS.length} shown</span>
      </div>

      <div className="dj-card flex flex-col gap-1 p-2">
        {RUNS.map((r) => (
          <Link key={r.id} href={`/demo/admin/data-quality?run=${r.id}`} className="dj-row" style={{ textDecoration: 'none', color: 'inherit' }}>
            <OrgMark name={r.source} />
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <span style={{ fontWeight: 600 }}>{r.source}</span>
                <span className="dj-faint">{r.when} UTC</span>
                {r.reader && <span className="dj-chip">{r.reader}</span>}
              </div>
              <div className="dj-muted truncate">{r.message}</div>
            </div>
            <span className="hidden sm:inline-flex">
              <Tip label={`${r.inserted} inserted · ${r.updated} updated · ${r.expired} expired · ${r.rejected} rejected`}>
                <span className="dj-chip" style={{ fontVariantNumeric: 'tabular-nums' }}>
                  {r.found} found
                </span>
              </Tip>
            </span>
            <span className="dj-chip" data-tone={STATUS_TONE[r.status]}>
              {r.status}
            </span>
          </Link>
        ))}
      </div>
    </div>
  );
}
