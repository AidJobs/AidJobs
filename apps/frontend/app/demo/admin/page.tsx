'use client';

import Link from 'next/link';
import { AlertTriangle, ArrowUpRight, CalendarClock, Check, Circle, Clock, ScanSearch } from 'lucide-react';
import Tip from '../_components/Tip';
import { Bar, Gauge, Sparkline } from '../_components/Charts';
import { displayOrg, OrgMark } from '../_components/PublicDemo';
import {
  ALERTS,
  CHECKLIST,
  DEMO_AS_OF,
  DEMO_AS_OF_SHORT,
  FOUND_HISTORY,
  PROBE_EXAMPLES,
  RUNS,
  TOTALS,
  dashboardSources,
  liveSources,
  pausedSources,
  upcomingCrawls,
} from '../_lib/adminData';

function Stat({
  label,
  value,
  chip,
  hint,
}: {
  label: string;
  value: string | number;
  chip?: { text: string; tone?: 'sage' | 'amber' | 'red' };
  hint: string;
}) {
  return (
    <Tip label={hint}>
      <div className="dj-card flex w-full flex-col gap-1 p-4">
        <span className="dj-muted">{label}</span>
        <div className="flex items-end gap-2">
          <span className="dj-number">{value}</span>
          {chip && (
            <span className="dj-chip mb-1" data-tone={chip.tone}>
              {chip.text}
            </span>
          )}
        </div>
      </div>
    </Tip>
  );
}

const STATUS_TONE: Record<string, 'sage' | 'amber' | 'red' | undefined> = {
  ok: 'sage',
  warn: 'amber',
  partial: 'amber',
  failed: 'red',
};

export default function DemoAdminDashboard() {
  const unicef = dashboardSources().find((s) => s.id === 'unicef');
  const failedRecent = RUNS.filter((r) => r.status === 'failed').length;
  const live = liveSources().length;
  const paused = pausedSources().length;
  const healthRows = dashboardSources();
  const upcoming = upcomingCrawls();

  return (
    <div className="mx-auto flex max-w-[1280px] flex-col gap-5 px-4 pb-24 pt-6 lg:px-8 lg:pb-8">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="dj-muted" style={{ margin: 0 }}>
            Monday, {DEMO_AS_OF}
          </p>
          <h1 className="dj-display" style={{ margin: 0 }}>
            Dashboard
          </h1>
        </div>
        <span className="dj-chip">Demo data · ledger, {DEMO_AS_OF_SHORT}</span>
      </div>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat
          label="Open on the site"
          value={TOTALS.openOnSite}
          chip={{ text: `+${TOTALS.addedThisWeek} this week`, tone: 'sage' }}
          hint={`Ledger-based estimate after city backfill, One Acre Fund, and the UN careers feed. Active ${TOTALS.active}; expired about ${TOTALS.expired}.`}
        />
        <Stat
          label="Sources live"
          value={live}
          chip={{ text: `${paused} paused`, tone: 'amber' }}
          hint={`${TOTALS.sourcesTotal} sources total. Oxfam GB paused for WAF.`}
        />
        <Stat
          label="Recent crawls shown"
          value={RUNS.length}
          chip={{ text: `${failedRecent} failed`, tone: 'red' }}
          hint="Sample of verified ledger crawls, not a full 7-day production pull."
        />
        <Stat
          label="Needs review"
          value={TOTALS.needsReview}
          chip={{ text: 'WAF · pause', tone: 'amber' }}
          hint="Oxfam GB paused; UNICEF still partial on page 7."
        />
      </div>

      <div className="grid grid-cols-1 gap-3 lg:grid-cols-3">
        <section className="dj-card flex flex-col gap-3 p-4 lg:col-span-1">
          <div className="flex items-center justify-between">
            <h2 className="dj-title" style={{ margin: 0 }}>
              Source health
            </h2>
            <Tip label="Open Sources">
              <Link href="/demo/admin/sources" className="dj-icon-btn" aria-label="Open Sources">
                <ArrowUpRight size={14} strokeWidth={1.8} />
              </Link>
            </Tip>
          </div>
          {healthRows.map((s) => (
            <div key={s.id} className="flex items-center gap-3">
              <OrgMark name={s.org} size={28} />
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2">
                  <div className="truncate" style={{ fontWeight: 600 }}>
                    {displayOrg(s.org)}
                  </div>
                  {s.status === 'paused' && (
                    <span className="dj-chip" data-tone="amber">
                      Paused
                    </span>
                  )}
                </div>
                <div className="dj-faint truncate">
                  {s.reader} · last {s.lastCrawl}
                </div>
                <div className="mt-1.5">
                  <Bar pct={s.health} />
                </div>
              </div>
              <Sparkline values={FOUND_HISTORY[s.id] ?? []} label={`${displayOrg(s.org)}: jobs found per crawl`} />
            </div>
          ))}
          <Link href="/demo/admin/sources" className="dj-muted self-start" style={{ fontSize: 12 }}>
            All {TOTALS.sourcesTotal} sources →
          </Link>
        </section>

        <section className="dj-card flex flex-col items-center gap-2 p-4">
          <div className="flex w-full items-center justify-between">
            <h2 className="dj-title" style={{ margin: 0 }}>
              Listing completeness
            </h2>
            <span className="dj-chip">UNICEF</span>
          </div>
          {unicef && unicef.expected && (
            <>
              <Gauge value={unicef.found} total={unicef.expected} />
              <div className="-mt-12 text-center">
                <div className="dj-number">{Math.round((unicef.found / unicef.expected) * 100)}%</div>
                <div className="dj-muted">
                  {unicef.found} of {unicef.expected} jobs read
                </div>
              </div>
              <p className="dj-faint mt-2 text-center" style={{ margin: 0 }}>
                {unicef.note}
              </p>
              <div className="mt-2 flex flex-wrap justify-center gap-1">
                <span className="dj-chip" data-tone="sage">
                  Greenhouse counts
                </span>
                <span className="dj-chip" data-tone="sage">
                  Workable counts
                </span>
                <span className="dj-chip">RSS uncounted</span>
              </div>
            </>
          )}
        </section>

        <section className="dj-card flex flex-col gap-3 p-4">
          <div className="flex items-center justify-between">
            <h2 className="dj-title" style={{ margin: 0 }}>
              Upcoming crawls
            </h2>
            <CalendarClock size={15} strokeWidth={1.8} className="dj-faint" />
          </div>
          {upcoming.map((s) => (
            <div key={s.id} className="flex items-center gap-3">
              <div className="w-[96px] shrink-0" style={{ fontWeight: 600, fontVariantNumeric: 'tabular-nums' }}>
                {s.nextCrawl ?? '—'}
              </div>
              <div className="min-w-0 flex-1 border-l pl-3 dj-hair">
                <div className="truncate">{displayOrg(s.org)}</div>
                <div className="dj-faint">
                  {s.schedule} · {s.reader}
                </div>
              </div>
            </div>
          ))}
          {upcoming.length === 0 && <p className="dj-muted">No next-run times in this demo sample.</p>}
        </section>
      </div>

      <div className="grid grid-cols-1 gap-3 lg:grid-cols-3">
        <section className="dj-card flex flex-col gap-1 p-4 lg:col-span-2">
          <div className="mb-1 flex items-center justify-between">
            <h2 className="dj-title" style={{ margin: 0 }}>
              Recent crawls
            </h2>
            <Link href="/demo/admin/crawls" className="dj-muted" style={{ fontSize: 12 }}>
              Full list →
            </Link>
          </div>
          {RUNS.map((r) => (
            <Link key={r.id} href={`/demo/admin/data-quality?run=${r.id}`} className="dj-row" style={{ textDecoration: 'none', color: 'inherit' }}>
              <OrgMark name={r.source} />
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span style={{ fontWeight: 600 }}>{r.source}</span>
                  <span className="dj-faint">{r.when}</span>
                  {r.reader && <span className="dj-chip">{r.reader}</span>}
                </div>
                <div className="dj-muted truncate">{r.message}</div>
              </div>
              <span className="hidden sm:inline-flex">
                <Tip label={`${r.inserted} inserted, ${r.updated} updated, ${r.expired} expired, ${r.rejected} rejected`}>
                  <span className="dj-chip" style={{ fontVariantNumeric: 'tabular-nums' }}>
                    +{r.inserted} · ~{r.updated}
                    {r.expired ? ` · ×${r.expired}` : ''}
                  </span>
                </Tip>
              </span>
              <span className="dj-chip" data-tone={STATUS_TONE[r.status]}>
                {r.status}
              </span>
            </Link>
          ))}
        </section>

        <div className="flex flex-col gap-3">
          <section className="dj-card flex flex-col gap-2 p-4">
            <div className="flex items-center justify-between">
              <h2 className="dj-title" style={{ margin: 0 }}>
                Add a source
              </h2>
              <span className="dj-chip" data-tone="sage">
                W-40 · 4/4
              </span>
            </div>
            <p className="dj-muted" style={{ margin: 0 }}>
              Probe a listing URL, add pending, activate, then open crawl review. Inert in this demo.
            </p>
            <Tip label="Demo: does nothing">
              <button type="button" className="dj-pill self-start" aria-disabled="true" title="Demo: does nothing" style={{ background: 'var(--ink)', color: 'var(--on-ink)', border: 'none' }}>
                <ScanSearch size={14} strokeWidth={1.8} /> Probe listing URL
              </button>
            </Tip>
            {PROBE_EXAMPLES.map((p) => (
              <div key={p.url} className="dj-faint border-t pt-2 dj-hair">
                <div style={{ color: 'var(--text)', fontWeight: 560 }}>{p.admitted}</div>
                <div className="truncate">{p.reader}</div>
                <div className="truncate">{p.url.replace(/^https?:\/\//, '')}</div>
              </div>
            ))}
            {CHECKLIST.map((c) => (
              <div key={c.step} className="flex items-center gap-2">
                {c.done ? <Check size={15} style={{ color: 'var(--sage-7)' }} /> : <Circle size={15} className="dj-faint" />}
                <span>{c.step}</span>
              </div>
            ))}
            <p className="dj-faint" style={{ margin: 0 }}>
              Next growth: platform readers for held Batch 4 HTML sites.
            </p>
          </section>
          <section className="dj-card flex flex-col gap-2 p-4">
            <h2 className="dj-title" style={{ margin: 0 }}>
              Alerts
            </h2>
            {ALERTS.map((a) => (
              <div key={a.text} className="flex items-start gap-2">
                {a.tone === 'red' ? (
                  <AlertTriangle size={14} style={{ color: 'var(--red)', marginTop: 2 }} />
                ) : (
                  <Clock size={14} style={{ color: 'var(--amber)', marginTop: 2 }} />
                )}
                <span>{a.text}</span>
              </div>
            ))}
          </section>
        </div>
      </div>
    </div>
  );
}
