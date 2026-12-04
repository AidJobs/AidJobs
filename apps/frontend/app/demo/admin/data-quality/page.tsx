'use client';

import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { Suspense, useMemo } from 'react';
import Tip from '../../_components/Tip';
import { OrgMark } from '../../_components/PublicDemo';
import { DEMO_AS_OF_SHORT, RUNS, crawlById } from '../../_lib/adminData';

const STATUS_TONE: Record<string, 'sage' | 'amber' | 'red' | undefined> = {
  ok: 'sage',
  warn: 'amber',
  partial: 'amber',
  failed: 'red',
};

function ReviewBody() {
  const params = useSearchParams();
  const runId = params.get('run') ?? RUNS[0]?.id;
  const run = useMemo(() => (runId ? crawlById(runId) : undefined) ?? RUNS[0], [runId]);

  if (!run) {
    return (
      <div className="dj-card p-5">
        <p className="dj-muted">No crawl sample in this demo.</p>
      </div>
    );
  }

  const counts = [
    { label: 'Found', value: run.found },
    { label: 'Inserted', value: run.inserted },
    { label: 'Updated', value: run.updated },
    { label: 'Expired', value: run.expired },
    { label: 'Rejected', value: run.rejected },
  ];

  return (
    <div className="flex flex-col gap-5">
      <div className="dj-card flex flex-col gap-3 p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex items-center gap-3">
            <OrgMark name={run.source} size={32} />
            <div>
              <div style={{ fontWeight: 650, fontSize: 15 }}>{run.source}</div>
              <div className="dj-muted">
                {run.when} UTC · {run.reader ?? 'reader unknown'}
              </div>
            </div>
          </div>
          <span className="dj-chip" data-tone={STATUS_TONE[run.status]}>
            {run.status}
          </span>
        </div>
        <p className="dj-muted" style={{ margin: 0 }}>
          {run.message}
        </p>
        <div className="flex flex-wrap gap-2">
          {run.listingComplete === true && (
            <span className="dj-chip" data-tone="sage">
              Listing complete
            </span>
          )}
          {run.listingComplete === false && <span className="dj-chip" data-tone="amber">Listing partial / not counted</span>}
          {run.listingComplete == null && <span className="dj-chip">Listing unknown</span>}
          <span className="dj-chip">Inert review · no SQL</span>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
        {counts.map((c) => (
          <div key={c.label} className="dj-card flex flex-col gap-1 p-4">
            <span className="dj-muted">{c.label}</span>
            <span className="dj-number" style={{ fontSize: 28 }}>
              {c.value}
            </span>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
        <section className="dj-card flex flex-col gap-3 p-5">
          <h2 className="dj-title" style={{ margin: 0 }}>
            Field fill rates
          </h2>
          {run.fill ? (
            <div className="flex flex-col gap-2">
              {Object.entries(run.fill).map(([k, v]) => (
                <div key={k} className="flex items-center justify-between gap-3">
                  <span className="capitalize">{k.replace('_', ' ')}</span>
                  <Tip label={`${v}% of found jobs`}>
                    <span className="dj-chip" data-tone={v >= 90 ? 'sage' : v >= 70 ? 'amber' : 'red'} style={{ fontVariantNumeric: 'tabular-nums' }}>
                      {v}%
                    </span>
                  </Tip>
                </div>
              ))}
            </div>
          ) : (
            <p className="dj-muted" style={{ margin: 0 }}>
              Fill rates were not recorded for this sample run.
            </p>
          )}
        </section>

        <section className="dj-card flex flex-col gap-3 p-5">
          <h2 className="dj-title" style={{ margin: 0 }}>
            Rejections
          </h2>
          {run.rejectionReasons && run.rejectionReasons.length > 0 ? (
            run.rejectionReasons.map((r) => (
              <div key={r.reason} className="flex items-center justify-between gap-3 border-t py-2 dj-hair">
                <code style={{ fontSize: 12 }}>{r.reason}</code>
                <span className="dj-chip">{r.count}</span>
              </div>
            ))
          ) : (
            <p className="dj-muted" style={{ margin: 0 }}>
              {run.rejected === 0 ? 'No rejections on this run.' : `${run.rejected} rejected; reason breakdown not in this sample.`}
            </p>
          )}
        </section>
      </div>

      <section className="dj-card flex flex-col gap-2 p-5">
        <h2 className="dj-title" style={{ margin: 0 }}>
          Other sample runs
        </h2>
        <div className="flex flex-wrap gap-2">
          {RUNS.map((r) => (
            <Link
              key={r.id}
              href={`/demo/admin/data-quality?run=${r.id}`}
              className="dj-pill"
              data-active={r.id === run.id}
              style={r.id === run.id ? { background: 'var(--ink)', color: 'var(--on-ink)', border: 'none' } : undefined}
            >
              {r.source} · {r.when}
            </Link>
          ))}
        </div>
      </section>
    </div>
  );
}

export default function DemoAdminDataQuality() {
  return (
    <div className="mx-auto flex max-w-[1280px] flex-col gap-5 px-4 pb-24 pt-6 lg:px-8 lg:pb-8">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="dj-display" style={{ margin: 0 }}>
            Crawl review
          </h1>
          <p className="dj-muted" style={{ margin: 0 }}>
            Data Quality menu · per-crawl found / insert / reject / fill (UX-20 / W-40). Demo {DEMO_AS_OF_SHORT}.
          </p>
        </div>
        <Link href="/demo/admin/crawls" className="dj-pill">
          All crawls
        </Link>
      </div>
      <Suspense fallback={<div className="dj-card p-5 dj-muted">Loading review…</div>}>
        <ReviewBody />
      </Suspense>
    </div>
  );
}
