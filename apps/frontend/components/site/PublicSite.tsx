'use client';

import {
  Award,
  Bookmark,
  Briefcase,
  BriefcaseBusiness,
  CircleDashed,
  Check,
  ChevronDown,
  ChevronRight,
  Clock,
  Crown,
  FileSignature,
  Globe,
  GraduationCap,
  HandHelping,
  House,
  Languages,
  Layers,
  MapPin,
  Menu,
  Mountain,
  RefreshCw,
  Search,
  SlidersHorizontal,
  Sprout,
  Target,
  Timer,
  TriangleAlert,
  TrendingUp,
  Users,
  X,
} from 'lucide-react';
import AidJobsLogo from '@/components/AidJobsLogo';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type Dispatch,
  type MouseEvent as ReactMouseEvent,
  type ReactNode,
  type SetStateAction,
  type UIEvent,
} from 'react';
import dynamic from 'next/dynamic';
import BottomSheet, { useIsPhone } from './BottomSheet';
import DayStrip, { type DayGroup } from './DayStrip';
import Flag from './Flag';
import type { MenuEntry, MenuSection } from './SideMenu';
import { bootInitialPersistent, usePersistentState, useSiteBoot } from './SiteRoot';

/** Heavy chrome: own chunks so first paint / SEO island is not blocked on their parse. */
const Composer = dynamic(() => import('./Composer'), { ssr: true });
const SideMenu = dynamic(() => import('./SideMenu'), { ssr: true });

/** First interactive JobRows on hydrate; remaining rows after idle / near-end scroll (TBT). */
const INTERACTIVE_LIST_FIRST = 25;
import { SPLIT_DEFAULT, SPLIT_KEY } from '@/lib/site/siteBootPrefs';
import Tip from './Tip';
import {
  draftAfterCommit,
  draftFromSnapshot,
  emptyDraft,
  type CommitSnapshot,
  type ComposerDraft,
} from '@/lib/site/composerDraft';
import { commitPromotedSnapshot, promoteCommitSnapshot } from '@/lib/site/composerPromote';
import { jobMatchesTokens } from '@/lib/site/composerSuggest';
import { countryName } from '@/lib/site/countries';
import { matchesTextQuery } from '@/lib/site/textMatch';
import {
  commitFromRecentSearch,
  parseRecent,
  pushRecent,
  readRecent,
  recentFromCommit,
  removeRecent,
  RECENT_KEY,
  type RecentItem,
} from '@/lib/site/recentHistory';
import {
  countBy,
  DEADLINE_LABELS,
  formatDate,
  formatLongDate,
  initials,
  isOpen,
  isRemoteModality,
  localDay,
  matchesDeadline,
  normaliseJobs,
  recommendedOrder,
  sortByDeadline,
  OLD_DAYS,
  SOON_DAYS,
  STALE_DAYS,
  utcDay,
  workModalityLabel,
  WORK_STYLE_REMOTE_LABEL,
  type DayOf,
  type DeadlineFilter,
  type Job,
  type RawJob,
} from '@/lib/site/jobs';
import type { InitialJobsSeed } from '@/lib/site/initialJobsSeed';
import { jobPath } from '@/lib/site/jobPath';
import {
  countryLandingSlug,
  orgLandingPath,
  pathFor,
  slugifyLabel,
} from '@/lib/site/landingPaths';
import { factualDescription, loadPublicJob } from '@/lib/site/loadPublicJob';
import { roleDecisionBlurb } from '@/lib/site/roleDecisionBlurb';
import { HOME_PATH as HOME } from '@/lib/site/siteUrl';
import { scheduleIdle } from '@/lib/site/scheduleIdle';
import { canShowClosingSeedFallback, closingCountForDisplay } from '@/lib/site/discoveryListState';
import {
  useDiscoveryList,
  type DiscoveryListQuery,
} from '@/lib/site/useDiscoveryList';
import {
  contractChipHint,
  EMPTY_FACTS,
  LEVELS,
  SECTOR_SDG,
  sectorProvenanceHint,
  type Contract,
  type Facts,
} from '@/lib/site/facts';
import { LANGUAGE_MARKS, MENU_DIGRAPHS } from '@/lib/site/menuDigraphs';
import JobActions from './job/JobActions';
import JobFactChips from './job/JobFactChips';
import JobOverview from './job/JobOverview';

type JobF = Job & { facts: Facts };
type View = 'all' | 'saved';
type PopoverKey = 'sector' | 'org' | 'country' | 'deadline';

/** Shared title-fact lead-in. Package D: facet-specific clear rows (not a renamed Not stated). */
/** One-line section tips (expanded Info only; collapsed pop-outs omit body copy). */
const CONTRACT_SECTION_HINT = 'Type of appointment from the listing.';
const LEVEL_SECTION_HINT = 'Seniority from UN grades and title words.';
const OPEN_TO_SECTION_HINT = 'International candidates; leave blank for any.';
const WORK_SECTION_HINT = 'Remote or home-based; leave blank for any.';
const LANGUAGE_SECTION_HINT = 'Language the advert is written in.';
const ALL_OPEN_ROLES_LABEL = 'All open roles';
/** Level clear row — same behaviour as Contract's All open roles; facet-specific wording. */
const ANY_LEVEL_LABEL = 'Any level';

export function displayOrg(name: string): string {
  return name.replace(/\s*\(.*?\)\s*/g, ' ').trim();
}

export function OrgMark({ name, size = 22 }: { name: string; size?: number }) {
  return (
    <span className="aj-mark" style={{ width: size, height: size, fontSize: size < 20 ? 8 : 10, borderRadius: size < 20 ? 5 : 7 }} aria-hidden>
      {initials(name)}
    </span>
  );
}

export function DaysChip({ job }: { job: Job }) {
  if (job.daysLeft === null) {
    if (!job.facts?.rolling) return null;
    return (
      <Tip label="Applications are reviewed on a rolling basis or until filled">
        <span className="aj-chip" tabIndex={0}>
          <Clock size={11} strokeWidth={2} />
          Rolling
        </span>
      </Tip>
    );
  }
  const d = job.daysLeft;
  const tone = d <= 3 ? 'red' : d <= SOON_DAYS ? 'amber' : undefined;
  const text = d === 0 ? 'Today' : `${d}d`;
  return (
    <Tip label={`Closes ${formatLongDate(job.deadline)}${d === 0 ? ', today' : `, in ${d} day${d === 1 ? '' : 's'}`}`}>
      <span className="aj-chip" data-tone={tone} tabIndex={0}>
        <Clock size={11} strokeWidth={2} />
        {text}
      </span>
    </Tip>
  );
}

function seenLabel(days: number): string {
  if (days === 0) return 'today';
  if (days === 1) return 'yesterday';
  return `${days} days ago`;
}

function Freshness({ job }: { job: Job }) {
  if (job.seenDaysAgo === null) return null;
  const org = displayOrg(job.org);
  const when = formatDate(job.last_seen_at ?? null);
  if (job.seenDaysAgo > OLD_DAYS) {
    return (
      <div className="flex items-start gap-2" style={{ color: 'var(--amber)' }}>
        <TriangleAlert size={14} strokeWidth={1.8} style={{ marginTop: 1, flexShrink: 0 }} />
        <span>
          Not found on the {org} site since {when}. It may have closed.
        </span>
      </div>
    );
  }
  if (job.seenDaysAgo > STALE_DAYS) {
    return (
      <Tip label={`AidJobs has not found this job on the ${org} site since ${when}. Check the deadline before applying.`}>
        <span className="aj-muted flex items-center gap-2" tabIndex={0}>
          <RefreshCw size={14} strokeWidth={1.8} style={{ color: 'var(--amber)' }} />
          <span>
            Last confirmed on the {org} site on {when}
          </span>
        </span>
      </Tip>
    );
  }
  return (
    <Tip label={`AidJobs last found this job on the ${org} site on ${when}`}>
      <span className="flex items-center gap-2" tabIndex={0}>
        <RefreshCw size={14} strokeWidth={1.8} style={{ color: 'var(--sage-7)' }} />
        <span>
          Checked on the {org} site {seenLabel(job.seenDaysAgo)}
        </span>
      </span>
    </Tip>
  );
}

const COMMON_WORDS = new Set(
  'officer consultant consultancy specialist national international position temporary fixed term months month days programme program unicef assistant associate support senior with from based remote office open only candidates nationals for and the des pour'.split(
    ' ',
  ),
);

/** UNICEF region and office codes that appear in titles but say nothing about the work. */
const PLACE_CODES = new Set('ecar esar wcar mena lacr eapr nyhq gpd'.split(' '));

function placeWords(job: Job): string[] {
  return `${job.place ?? ''} ${job.country ?? ''}`.toLowerCase().split(/[^a-zà-ÿ]+/).filter(Boolean);
}

function keyWords(title: string, exclude: Set<string> = new Set()): Set<string> {
  return new Set(
    title
      .toLowerCase()
      .split(/[^a-zà-ÿ&]+/)
      .filter((w) => w.length > 3 && !COMMON_WORDS.has(w) && !PLACE_CODES.has(w) && !exclude.has(w)),
  );
}

type Similar = { job: JobF; why: string };

/** Up to four open jobs that share the most with this one, at most two per organisation. Each says why. */
function similarJobs(job: JobF, all: JobF[]): Similar[] {
  const words = keyWords(job.title);
  const scored = all
    .filter((j) => j.id !== job.id && (j.seenDaysAgo === null || j.seenDaysAgo <= OLD_DAYS))
    .map((j) => {
      const reasons: string[] = [];
      let score = 0;
      let content = 0;
      for (const s of j.facts.sdgs) {
        if (job.facts.sdgs.some((x) => x.goal === s.goal)) {
          score += 3;
          content += 1;
          reasons.push(`SDG ${s.goal}`);
        }
      }
      const places = new Set([...placeWords(job), ...placeWords(j)]);
      const shared = [...keyWords(j.title, places)].filter((w) => words.has(w)).slice(0, 3);
      if (shared.length) {
        score += shared.length;
        content += shared.length;
        reasons.push(`"${shared.join(', ')}"`);
      }
      if (content === 0) return { job: j, score: 0, why: '' };
      if (job.facts.contract && j.facts.contract === job.facts.contract) {
        score += 2;
        reasons.push(j.facts.contract);
      }
      if (job.iso && j.iso === job.iso && j.country) {
        score += 2;
        reasons.push(j.country);
      }
      if (job.facts.openTo && j.facts.openTo === job.facts.openTo) score += 1;
      if (job.facts.remote && j.facts.remote) {
        score += 1;
        reasons.push('Remote');
      }
      return { job: j, score, why: reasons.join(' · ') };
    })
    .filter((s) => s.score >= 3 && s.why)
    .sort((a, b) => b.score - a.score || (a.job.daysLeft ?? 999) - (b.job.daysLeft ?? 999));
  const perOrg = new Map<string, number>();
  const out: Similar[] = [];
  for (const s of scored) {
    const n = perOrg.get(s.job.org) ?? 0;
    if (n >= 2) continue;
    perOrg.set(s.job.org, n + 1);
    out.push({ job: s.job, why: s.why });
    if (out.length === 4) break;
  }
  return out;
}

function matchesText(job: Job, query: string): boolean {
  const scopeText =
    job.locationScope === 'global_roster'
      ? 'global roster'
      : job.locationScope === 'other_places'
        ? 'other places'
        : job.locationScope === 'unlisted'
          ? 'country not listed'
          : '';
  const modality = workModalityLabel(job)?.toLowerCase() ?? '';
  const hay = `${job.title} ${job.org} ${job.place ?? ''} ${job.country ?? ''} ${scopeText} ${modality}`;
  return matchesTextQuery(hay, query);
}

function scopeFallbackLabel(scope: Job['locationScope']): string {
  if (scope === 'global_roster') return 'Global / Roster';
  if (scope === 'other_places') return 'Other places';
  return 'Country not listed';
}

/** Compact " · Place · Remote" suffix for similar-job lines. */
function placeSubtitle(job: Job): string {
  const base =
    job.country ??
    (job.locationScope === 'global_roster' ? scopeFallbackLabel(job.locationScope) : job.place) ??
    (job.locationScope === 'unlisted' || job.locationScope === 'other_places'
      ? scopeFallbackLabel(job.locationScope)
      : null);
  const parts = [base, workModalityLabel(job)].filter(Boolean);
  return parts.length ? ` · ${parts.join(' · ')}` : '';
}

/** Place row: duty-station / scope, plus Work style modality mark (Remote / Home-based / Hybrid). */
function PlaceMark({ job, orgFallback }: { job: Job; orgFallback?: string }) {
  const modalityLabel = workModalityLabel(job);
  const placeText =
    job.country ??
    job.place ??
    (job.locationScope === 'global_roster' || job.locationScope === 'other_places' || job.locationScope === 'unlisted'
      ? scopeFallbackLabel(job.locationScope)
      : (orgFallback ?? null));
  // Avoid "Country not listed · Remote" when there is no place and the job is remote — show modality once.
  const showPlace = placeText && !(modalityLabel && !job.iso && !job.place && job.locationScope === 'unlisted');
  return (
    <span className="aj-job-meta-place">
      {job.iso ? (
        <Flag iso={job.iso} title={job.country} />
      ) : job.locationScope === 'global_roster' ? (
        <Globe size={13} strokeWidth={1.8} className="aj-faint shrink-0" aria-hidden />
      ) : job.locationScope === 'other_places' ? (
        <MapPin size={13} strokeWidth={1.8} className="aj-faint shrink-0" aria-hidden />
      ) : null}
      {showPlace && <span className="aj-job-meta-text">{placeText}</span>}
      {modalityLabel && (
        <>
          {showPlace && (
            <span className="aj-faint shrink-0" aria-hidden>
              ·
            </span>
          )}
          <House size={13} strokeWidth={1.8} className="aj-faint shrink-0" aria-hidden />
          <span className="aj-job-meta-text">{modalityLabel}</span>
        </>
      )}
    </span>
  );
}

export function FilterPill({
  label,
  icon,
  value,
  open,
  onOpen,
  onClear,
  resultCount,
  tall,
  children,
}: {
  label: string;
  icon: ReactNode;
  value: string | null;
  open: boolean;
  onOpen: () => void;
  onClear: () => void;
  /** Jobs that match with this filter applied; shown on the phone sheet's button. */
  resultCount?: number;
  tall?: boolean;
  children: ReactNode;
}) {
  const phone = useIsPhone();
  const panel = !open ? null : phone ? (
    <BottomSheet
      title={label}
      subtitle={value ?? undefined}
      tall={tall}
      onClose={onOpen}
      action={
        value ? (
          <button type="button" className="aj-text-btn" onClick={onClear}>
            Clear
          </button>
        ) : undefined
      }
      footer={
        <button type="button" className="aj-ink-btn w-full justify-center" style={{ height: 44 }} onClick={onOpen}>
          {resultCount === undefined
            ? 'Updating…'
            : resultCount === 0
              ? 'No jobs match'
              : `Show ${resultCount} ${resultCount === 1 ? 'job' : 'jobs'}`}
        </button>
      }
    >
      {children}
    </BottomSheet>
  ) : (
    <div className="aj-popover absolute left-0 top-[calc(100%+6px)] flex flex-col">{children}</div>
  );
  return (
    <div className="relative shrink-0">
      <button type="button" className="aj-pill" data-active={value ? 'true' : 'false'} onClick={onOpen} aria-expanded={open} aria-haspopup="listbox">
        {icon}
        <span className="max-w-[140px] truncate">{value ?? label}</span>
        {value ? (
          <span
            role="button"
            tabIndex={0}
            aria-label={`Clear ${label}`}
            onClick={(e) => {
              e.stopPropagation();
              onClear();
            }}
            onKeyDown={(e) => {
              if (e.key === 'Enter') {
                e.stopPropagation();
                onClear();
              }
            }}
            className="inline-flex"
          >
            <X size={12} strokeWidth={2} />
          </span>
        ) : (
          <ChevronDown size={13} strokeWidth={1.8} />
        )}
      </button>
      {panel}
    </div>
  );
}

export function OptionList({
  options,
  selected,
  onPick,
  searchable,
  placeholder,
}: {
  options: Array<{ key: string; label: string; count: number; lead?: ReactNode; href?: string }>;
  selected: string | string[] | null;
  onPick: (key: string) => void;
  searchable?: boolean;
  placeholder?: string;
}) {
  const phone = useIsPhone();
  const [q, setQ] = useState('');
  const picked = Array.isArray(selected) ? selected : selected ? [selected] : [];
  // Long lists show earlier picks first, fixed at opening so rows do not jump while tapping.
  const [pinned] = useState(() => (options.length > 8 ? picked : []));
  const needle = q.trim().toLowerCase();
  const top = needle ? [] : options.filter((o) => pinned.includes(o.key));
  const rest = options.filter((o) => o.label.toLowerCase().includes(needle) && (needle !== '' || !pinned.includes(o.key)));
  const row = (o: (typeof options)[number]) => {
    const on = picked.includes(o.key);
    // Filter sheets pick only — landing discovery moves to the composer (UX-32);
    // OptionList must not render landing chevrons (see landings.test).
    return (
      <button key={o.key} type="button" className="aj-option" data-active={on} onClick={() => onPick(o.key)} role="option" aria-selected={on}>
        {o.lead}
        <span className="min-w-0 flex-1 truncate">{o.label}</span>
        <span className="aj-faint" style={{ fontVariantNumeric: 'tabular-nums' }}>
          {o.count}
        </span>
        <span className="flex w-[14px] shrink-0 justify-center">{on && <Check size={14} strokeWidth={2.2} style={{ color: 'var(--sage-7)' }} />}</span>
      </button>
    );
  };
  return (
    <>
      {searchable && (
        <div className="relative mb-1 shrink-0">
          <Search size={13} className="aj-faint pointer-events-none absolute left-3 top-1/2 -translate-y-1/2" />
          <input autoFocus={!phone} className="aj-input" style={{ height: phone ? 40 : 32 }} placeholder={placeholder} value={q} onChange={(e) => setQ(e.target.value)} aria-label={placeholder} />
        </div>
      )}
      <div className="aj-scroll min-h-0 flex-1 pb-1" role="listbox" aria-multiselectable={Array.isArray(selected)}>
        {top.length > 0 && (
          <>
            <div className="aj-option-label">Selected</div>
            {top.map(row)}
            <div className="aj-option-label">All</div>
          </>
        )}
        {rest.map(row)}
        {top.length === 0 && rest.length === 0 && <div className="aj-faint px-2 py-3">Nothing matches</div>}
      </div>
    </>
  );
}

function JobRow({
  job,
  active,
  saved,
  onOpen,
  onToggleSave,
}: {
  job: JobF;
  active: boolean;
  saved: boolean;
  onOpen: () => void;
  onToggleSave: () => void;
}) {
  return (
    <div
      className="aj-row"
      data-active={active}
      onClick={onOpen}
      aria-label={`${job.title}, ${displayOrg(job.org)}`}
    >
      <OrgMark name={job.org} />
      <div className="min-w-0 flex-1">
        <div className="line-clamp-2 lg:line-clamp-1" style={{ fontSize: 13, fontWeight: 560, lineHeight: 1.35 }}>
          <Link
            href={jobPath(job.title, job.id)}
            prefetch={false}
            style={{ color: 'inherit', textDecoration: 'none' }}
            onClick={(e: ReactMouseEvent<HTMLAnchorElement>) => {
              e.stopPropagation();
              if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;
              e.preventDefault();
              onOpen();
            }}
          >
            {job.title}
          </Link>
        </div>
        <div className="aj-job-meta aj-muted">
          <span className="aj-job-meta-org">{displayOrg(job.org)}</span>
          <span className="aj-faint" aria-hidden>
            ·
          </span>
          <PlaceMark job={job} />
          {job.facts.sectors[0] && (
            <>
              <span className="aj-faint" aria-hidden>
                ·
              </span>
              <Tip
                className="aj-job-meta-fact"
                label={sectorProvenanceHint(
                  job.facts.sector_primary[0]?.provenance ?? job.facts.sector_provenance,
                )}
              >
                <span className="aj-job-meta-text" tabIndex={0}>
                  {job.facts.sectors[0]}
                </span>
              </Tip>
            </>
          )}
          {job.facts.contract && (
            <>
              <span className="aj-faint" aria-hidden>
                ·
              </span>
              <Tip className="aj-job-meta-fact" label={contractChipHint(job.title, job.facts.contract)}>
                <span className="aj-job-meta-text" tabIndex={0}>
                  {job.facts.contract}
                </span>
              </Tip>
            </>
          )}
          {job.facts.sdgs.slice(0, 1).map((s) => {
            const more = job.facts.sdgs.length > 1 ? ` (and ${job.facts.sdgs.length - 1} more)` : '';
            const base = `SDG ${s.goal}: ${s.name}${more}`;
            const sdgProv =
              job.facts.sdg_primary.find((x) => x.goal === s.goal)?.provenance ??
              job.facts.sdg_primary[0]?.provenance;
            const tip = sdgProv ? `${base}. ${sectorProvenanceHint(sdgProv)}` : base;
            return (
              <Tip key={s.goal} className="aj-job-meta-sdg" label={tip}>
                <span className="aj-sdg" tabIndex={0}>
                  <span className="aj-sdg-dot" style={{ background: s.colour }} aria-hidden />
                  SDG {s.goal}
                </span>
              </Tip>
            );
          })}
        </div>
      </div>
      {job.seenDaysAgo !== null && job.seenDaysAgo > OLD_DAYS && (
        <Tip label={`Not found on the ${displayOrg(job.org)} site since ${formatDate(job.last_seen_at ?? null)}. It may have closed.`}>
          <span className="inline-flex" tabIndex={0} style={{ color: 'var(--amber)' }} aria-label="Not seen recently on the employer site">
            <TriangleAlert size={14} strokeWidth={1.8} />
          </span>
        </Tip>
      )}
      <DaysChip job={job} />
      <Tip label={saved ? 'Saved on this device. Remove' : 'Save on this device'}>
        <button
          type="button"
          className="aj-icon-btn"
          data-active={saved}
          style={{ width: 28, height: 28, border: saved ? undefined : 'none', background: saved ? undefined : 'transparent' }}
          aria-label={saved ? 'Remove from saved' : 'Save job'}
          aria-pressed={saved}
          onClick={(e) => {
            e.stopPropagation();
            onToggleSave();
          }}
        >
          <Bookmark size={14} strokeWidth={1.8} fill={saved ? 'currentColor' : 'none'} />
        </button>
      </Tip>
    </div>
  );
}

function JobDetail({
  job,
  saved,
  sameOrg,
  sameCountry,
  similar,
  teaser,
  teaserLoading,
  leafHref,
  onOpenJob,
  onToggleSave,
  onClose,
  onPickOrg,
  onPickCountry,
  onToast,
}: {
  job: JobF;
  saved: boolean;
  sameOrg: number;
  sameCountry: number;
  similar: Similar[];
  /** Concise role overview; full text lives on the job leaf. */
  teaser: string | null;
  teaserLoading: boolean;
  leafHref: string;
  onOpenJob: (id: string) => void;
  onToggleSave: () => void;
  onClose: () => void;
  onPickOrg: () => void;
  onPickCountry: () => void;
  onToast: (msg: string) => void;
}) {
  const org = displayOrg(job.org);
  const f = job.facts;
  const modalityChip = workModalityLabel(job);
  const mailtoPlaceParts = [
    job.place ?? (job.locationScope === 'global_roster' ? scopeFallbackLabel(job.locationScope) : ''),
    modalityChip ?? '',
  ].filter(Boolean);
  const mailtoPlace = mailtoPlaceParts.join(', ');

  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center gap-2">
        <OrgMark name={job.org} />
        <span className="aj-muted min-w-0 flex-1 truncate">{org}</span>
        <Tip label="Close" side="bottom">
          <button type="button" className="aj-icon-btn" onClick={onClose} aria-label="Close job">
            <X size={15} strokeWidth={1.8} />
          </button>
        </Tip>
      </div>

      <h2 style={{ fontSize: 15, fontWeight: 650, lineHeight: 1.35, margin: 0 }}>{job.title}</h2>

      <div className="flex flex-col gap-2">
        <div className="flex items-center gap-2">
          <MapPin size={14} strokeWidth={1.8} className="aj-faint shrink-0" />
          <PlaceMark job={job} orgFallback={`Location on the ${org} vacancy page`} />
        </div>
        <div className="flex items-center gap-2">
          <Clock size={14} strokeWidth={1.8} className="aj-faint" />
          {job.deadline ? (
            <>
              <span>Closes {formatLongDate(job.deadline)}</span>
              <DaysChip job={job} />
            </>
          ) : f.rolling ? (
            <Tip label="Applications are reviewed on a rolling basis or until filled, as stated in the job description">
              <span tabIndex={0}>Rolling · Open until filled</span>
            </Tip>
          ) : (
            <span className="aj-muted">No deadline listed</span>
          )}
        </div>
        <Freshness job={job} />
      </div>

      <JobFactChips
        facts={f}
        title={job.title}
        modalityLabel={modalityChip}
        showCountryRemoteHint={Boolean(job.iso && modalityChip)}
      />

      <JobActions
        job={{
          id: job.id,
          title: job.title,
          org: job.org,
          apply_url: job.apply_url,
          deadline: job.deadline,
          rolling: f.rolling,
          placeLabel: mailtoPlace || null,
        }}
        orgLabel={org}
        shareUrl={leafHref}
        saved={saved}
        onToggleSave={onToggleSave}
        onToast={onToast}
      />

      <JobOverview blurb={teaser} loading={teaserLoading} leafHref={leafHref} />

      {similar.length > 0 && (
        <section className="flex flex-col gap-1" aria-label="Similar jobs">
          <div className="aj-section-label" style={{ padding: '2px 0 4px' }}>
            Similar jobs
          </div>
          {similar.map((s) => (
            <button key={s.job.id} type="button" className="aj-option" onClick={() => onOpenJob(s.job.id)}>
              <OrgMark name={s.job.org} size={18} />
              <span className="min-w-0 flex-1">
                <span className="block truncate" style={{ fontWeight: 560 }}>
                  {s.job.title}
                </span>
                <span className="aj-muted block truncate">
                  {displayOrg(s.job.org)}
                  {placeSubtitle(s.job)}
                </span>
                <span className="aj-faint block truncate">Shared: {s.why}</span>
              </span>
              <DaysChip job={s.job} />
            </button>
          ))}
        </section>
      )}

      <div className="flex flex-col gap-1">
        {sameOrg > 0 && (
          <button type="button" className="aj-option" onClick={onPickOrg}>
            <OrgMark name={job.org} size={18} />
            <span className="flex-1">More from {org}</span>
            <span className="aj-faint">{sameOrg}</span>
          </button>
        )}
        {sameCountry > 0 && job.country && (
          <button type="button" className="aj-option" onClick={onPickCountry}>
            <Flag iso={job.iso} title={job.country} />
            <span className="flex-1">More in {job.country}</span>
            <span className="aj-faint">{sameCountry}</span>
          </button>
        )}
      </div>
    </div>
  );
}

function dayLabel(d: number): string {
  if (d === 0) return 'Today';
  if (d === 1) return 'Tomorrow';
  return `In ${d} days`;
}

function ClosingSoon({
  groups,
  jobs,
  selectedDay,
  total,
  loading,
  onSelectDay,
  onOpen,
}: {
  groups: DayGroup[];
  jobs: JobF[];
  selectedDay: string | null;
  total: number;
  loading: boolean;
  onSelectDay: (date: string | null) => void;
  onOpen: (id: string) => void;
}) {
  const firstDay = groups[0]?.date ?? null;
  const day = selectedDay && groups.some((g) => g.date === selectedDay) ? selectedDay : firstDay;
  const dayMeta = groups.find((g) => g.date === day);
  const list = recommendedOrder(
    sortByDeadline(jobs.filter((j) => j.deadline === day && j.daysLeft !== null && j.daysLeft <= SOON_DAYS)),
  );
  const count = dayMeta?.count ?? list.length;
  const daysLeft = dayMeta?.daysLeft ?? list[0]?.daysLeft ?? 0;
  return (
    <div className="flex min-w-0 flex-col overflow-hidden">
      <div className="flex min-w-0 items-baseline justify-between gap-2 pb-2">
        <h2 className="aj-title min-w-0 truncate" style={{ fontSize: 15, margin: 0 }}>
          Closing in the next {SOON_DAYS} days
        </h2>
        <span className="aj-chip shrink-0" data-tone="sage">
          {total} roles
        </span>
      </div>
      {groups.length === 0 && !loading && (
        <p className="aj-muted">No deadlines in the next {SOON_DAYS} days.</p>
      )}
      {groups.length > 0 && (
        <DayStrip
          groups={groups}
          value={day}
          onChange={(d) => onSelectDay(d ?? firstDay)}
        />
      )}
      {day && (
        <section aria-label={`${dayLabel(daysLeft)}, ${formatLongDate(day)}`}>
          <div className="sticky top-0 z-10 flex items-center gap-2 py-2" style={{ background: 'var(--surface)' }}>
            <span style={{ fontWeight: 650 }}>{dayLabel(daysLeft)}</span>
            <span className="aj-faint">{formatLongDate(day)}</span>
            <span className="ml-auto aj-chip" data-tone={daysLeft <= 3 ? 'red' : 'amber'}>
              {count}
            </span>
          </div>
          <div className="flex flex-col gap-0.5 pb-2">
            {loading && list.length === 0 && <p className="aj-muted px-1 py-2">Loading…</p>}
            {list.map((j) => (
              <button key={j.id} type="button" className="aj-option" onClick={() => onOpen(j.id)}>
                <OrgMark name={j.org} size={18} />
                <span className="min-w-0 flex-1 overflow-hidden">
                  <span className="block truncate" style={{ fontWeight: 560 }}>
                    {j.title}
                  </span>
                  <span className="aj-muted flex min-w-0 items-center gap-1.5 overflow-hidden">
                    <span className="min-w-0 shrink truncate">{displayOrg(j.org)}</span>
                    <PlaceMark job={j} />
                  </span>
                </span>
              </button>
            ))}
            {!loading && list.length === 0 && (
              <p className="aj-muted px-1 py-2">No roles close on this day.</p>
            )}
          </div>
        </section>
      )}
    </div>
  );
}

const CONTRACT_ICONS: Record<Contract, ReactNode> = {
  Consultancy: <BriefcaseBusiness size={15} strokeWidth={1.8} />,
  'Fixed term': <FileSignature size={15} strokeWidth={1.8} />,
  Temporary: <Timer size={15} strokeWidth={1.8} />,
  Internship: <GraduationCap size={15} strokeWidth={1.8} />,
  Fellowship: <Award size={15} strokeWidth={1.8} />,
};

const LEVEL_ICONS: Record<string, ReactNode> = {
  Entry: <Sprout size={15} strokeWidth={1.8} />,
  'Mid-career': <TrendingUp size={15} strokeWidth={1.8} />,
  Senior: <Mountain size={15} strokeWidth={1.8} />,
  Leadership: <Crown size={15} strokeWidth={1.8} />,
  'Support staff': <HandHelping size={15} strokeWidth={1.8} />,
};

function LanguageMark({ letters }: { letters: string }) {
  return (
    <span className="aj-digraph" aria-hidden>
      {letters}
    </span>
  );
}

type Facet = 'contract' | 'level' | 'openTo' | 'work' | 'language';
const FACETS: Facet[] = ['contract', 'level', 'openTo', 'work', 'language'];
const NO_PICKS: Record<Facet, string[]> = { contract: [], level: [], openTo: [], work: [], language: [] };
/** Value for jobs whose title says nothing on a facet, so every job is reachable through some choice. */
const NONE = '__none';
/** Country filter: multi-country / regional / roster. Remote is Work style only. */
const GLOBAL_ROSTER = '__global';
/** Country filter: real place text without a trusted country. */
const OTHER_PLACES = '__other_places';

function countryFilterKey(j: JobF): string {
  if (j.iso) return j.iso;
  if (j.locationScope === 'global_roster') return GLOBAL_ROSTER;
  if (j.locationScope === 'other_places') return OTHER_PLACES;
  return NONE;
}

function facetValue(j: JobF, f: Facet): string {
  if (f === 'contract') return j.facts.contract ?? NONE;
  if (f === 'level') return j.facts.level ?? NONE;
  // Package D Open to: only International is a positive filter; nationals fold into any.
  if (f === 'openTo') return j.facts.openTo === 'International' ? 'International' : NONE;
  if (f === 'work') return isRemoteModality(j) ? 'Remote' : NONE;
  return j.facts.language ?? NONE;
}

/** Phone job sheet. Pulling it down from the top of its content closes it, as with the filter sheets. */
function JobSheet({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const [drag, setDrag] = useState(0);
  const start = useRef<{ y: number; atTop: boolean } | null>(null);
  return (
    <div className="fixed inset-0 z-40 flex flex-col justify-end lg:hidden">
      <div className="flex-1" style={{ background: 'var(--scrim)' }} onClick={onClose} aria-hidden />
      <div
        className="aj-sheet aj-scroll max-h-[86vh] px-5 pb-8"
        role="dialog"
        aria-modal="true"
        aria-label={title}
        style={{ transform: drag ? `translateY(${drag}px)` : undefined, transition: drag ? 'none' : 'transform 160ms ease' }}
        onTouchStart={(e) => {
          start.current = { y: e.touches[0].clientY, atTop: e.currentTarget.scrollTop <= 0 };
        }}
        onTouchMove={(e) => {
          if (!start.current?.atTop) return;
          setDrag(Math.max(0, e.touches[0].clientY - start.current.y));
        }}
        onTouchEnd={() => {
          if (drag > 100) onClose();
          setDrag(0);
          start.current = null;
        }}
        onTouchCancel={() => {
          setDrag(0);
          start.current = null;
        }}
      >
        <div className="aj-grabber" />
        {children}
      </div>
    </div>
  );
}

type Load = 'ready' | 'loading' | 'failed';

function LoadState({ state, onRetry }: { state: Exclude<Load, 'ready'>; onRetry: () => void }) {
  return (
    <div className="flex flex-col items-start gap-2 px-3 py-8" role="status">
      <span className="aj-title">{state === 'loading' ? 'Loading jobs…' : 'Jobs could not be loaded'}</span>
      {state === 'failed' && (
        <>
          <span className="aj-muted">Please try again in a minute.</span>
          <button type="button" className="aj-pill" onClick={onRetry}>
            Try again
          </button>
        </>
      )}
    </div>
  );
}

/**
 * When `hasInitialJobs` is true, the first discovery page is embedded in `#aidjobs-initial-jobs`
 * (UX-11 PR 3 — not a full open-job dump). Soft-revalidate and filter/sort/page changes fetch one page.
 * `serverToday` is the day the cached page was made, read in UTC: the first render uses it so it matches the
 * server's HTML, then days left, "Today", and closed jobs follow the visitor's own clock and time zone.
 */
export default function PublicSite({
  hasInitialJobs,
  openCount: initialOpenCount = null,
  serverToday,
  initialSeed = null,
  closingFallback = null,
}: {
  hasInitialJobs: boolean;
  openCount?: number | null;
  serverToday: number;
  initialSeed?: InitialJobsSeed | null;
  closingFallback?: ReactNode;
}) {
  const router = useRouter();
  const [clock, setClock] = useState<{ today: number; dayOf: DayOf }>(() => ({ today: serverToday, dayOf: utcDay }));
  const { bootPhase } = useSiteBoot();
  const phone = useIsPhone();
  const [recent, setRecent] = usePersistentState<RecentItem[]>(RECENT_KEY, []);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    const sync = () => {
      const now = Date.now();
      const today = localDay(now);
      setClock((c) => (c.today === today && c.dayOf === localDay ? c : { today, dayOf: localDay }));
      clearTimeout(timer);
      const d = new Date(now);
      timer = setTimeout(sync, new Date(d.getFullYear(), d.getMonth(), d.getDate() + 1).getTime() - now + 1000);
    };
    // Phones pause timers in the background, so the day is also re-read whenever the page is shown again.
    const onShow = () => {
      if (document.visibilityState === 'visible') sync();
    };
    sync();
    document.addEventListener('visibilitychange', onShow);
    return () => {
      clearTimeout(timer);
      document.removeEventListener('visibilitychange', onShow);
    };
  }, []);

  const [view, setView] = useState<View>('all');
  const [orgs, setOrgs] = useState<string[]>([]);
  const [countries, setCountries] = useState<string[]>([]);
  const [deadlines, setDeadlines] = useState<DeadlineFilter[]>([]);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [compact, setCompact] = useState(false);
  const [picks, setPicks] = useState<Record<Facet, string[]>>(NO_PICKS);
  const [day, setDay] = useState<string | null>(null);
  const [sectors, setSectors] = useState<string[]>([]);
  /** UX-32: compose in draft; list uses committed snapshot only (Enter/Search). */
  const [composerDraft, setComposerDraft] = useState<ComposerDraft>(() => emptyDraft());
  const [composerCommitted, setComposerCommitted] = useState<CommitSnapshot | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [popover, setPopover] = useState<PopoverKey | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const [saved, setSaved] = usePersistentState<string[]>('aidjobs.saved', []);
  // UX-32: catalogues left the rail; title-fact facets stay on desktop (user, 5 Dec 2026).
  const [split, setSplit] = usePersistentState<number>(
    SPLIT_KEY,
    bootInitialPersistent(SPLIT_KEY, (p) => p.split, SPLIT_DEFAULT),
  );
  const [dragging, setDragging] = useState(false);
  /**
   * Progressive list: when `expandedListKey` matches the current query/view key, all first-page
   * rows are painted; otherwise only INTERACTIVE_LIST_FIRST (TBT). Key change resets without an effect.
   */
  const [expandedListKey, setExpandedListKey] = useState<string | null>(
    hasInitialJobs ? '__seed-first-page__' : null,
  );
  const listRevealKeyRef = useRef('');
  const mainRef = useRef<HTMLDivElement>(null);
  const pillsRef = useRef<HTMLDivElement>(null);
  const lastScroll = useRef(0);

  // Landing shell Saved deep link: /?saved=1 opens the Saved view once.
  useEffect(() => {
    if (typeof window === 'undefined') return;
    const params = new URLSearchParams(window.location.search);
    if (params.get('saved') !== '1') return;
    setView('saved');
    params.delete('saved');
    const next = params.toString();
    const url = `${window.location.pathname}${next ? `?${next}` : ''}${window.location.hash}`;
    window.history.replaceState(null, '', url);
  }, []);

  const committedMentions = composerCommitted?.mentions;
  const committedText = composerCommitted?.text ?? '';

  const discoveryQuery = useMemo<DiscoveryListQuery>(
    () => ({
      sort: 'recommended',
      q: committedText,
      orgs,
      countries,
      deadlines,
      sectors,
      contract: picks.contract,
      level: picks.level,
      openTo: picks.openTo,
      work: picks.work,
      language: picks.language,
      day,
      mentions: (committedMentions ?? []).map((m) => ({ kind: m.kind, key: m.key })),
      savedOnly: view === 'saved',
    }),
    [committedText, orgs, countries, deadlines, sectors, picks, day, committedMentions, view],
  );

  const discovery = useDiscoveryList({
    hasInitialJobs,
    bootPending: bootPhase === 'pending',
    initialOpenCount,
    initialSeed,
    query: discoveryQuery,
    todayMs: clock.today,
  });
  const {
    listJobs: rawListJobs,
    knownById,
    matchTotal,
    openCount,
    orgCatalogCount,
    facets: serverFacets,
    catalog: composerCatalog,
    closingJobs: rawClosingJobs,
    closingDayGroups,
    closingSelectedDay,
    closingTotal,
    closingMetaReady,
    closingEverSettled,
    closingPending,
    closingDayLoading,
    setClosingSelectedDay,
    load,
    listStale,
    loadingMore,
    hasMore,
    refresh: fetchJobs,
    loadMore,
    rememberJob,
  } = discovery;

  const normalize = useCallback(
    (raw: RawJob[]): JobF[] =>
      normaliseJobs(raw, clock.today, clock.dayOf)
        .filter(isOpen)
        .map((j) => ({ ...j, facts: j.facts ?? EMPTY_FACTS })),
    [clock],
  );

  const listJobs = useMemo(() => normalize(rawListJobs), [normalize, rawListJobs]);
  const closingJobs = useMemo(() => normalize(rawClosingJobs), [normalize, rawClosingJobs]);
  const knownJobs = useMemo(() => normalize([...knownById.values()]), [normalize, knownById]);

  /** Saved view: device-local ids over jobs we have already seen (returned pages + closing). */
  const savedJobs = useMemo(() => {
    const open = new Map(knownJobs.map((j) => [j.id, j]));
    return saved.map((id) => open.get(id)).filter((j): j is JobF => !!j);
  }, [knownJobs, saved]);

  /** Phone: fold the brand bar and heading away while reading down the list, bring them back on the way up. */
  const onListScroll = (e: UIEvent<HTMLDivElement>) => {
    const el = e.currentTarget;
    const top = el.scrollTop;
    const atBottom = top + el.clientHeight >= el.scrollHeight - 4;
    const nearEnd = top + el.clientHeight >= el.scrollHeight - 240;
    if (top < 40) setCompact(false);
    else if (top > lastScroll.current + 6) setCompact(true);
    else if (top < lastScroll.current - 6 && !atBottom) setCompact(false);
    lastScroll.current = top;
    // Expand deferred first-page rows before paging the API for the next page.
    if (nearEnd) setExpandedListKey(listRevealKeyRef.current);
    if (atBottom && hasMore && !loadingMore && view !== 'saved') loadMore();
  };

  /** Browse stays on `/` with optional `?job=`; the `/jobs/…` leaf is a separate page (Share / Read more). */
  const syncFromUrl = useCallback(() => {
    if (window.location.pathname !== '/' && window.location.pathname !== '') {
      setSelectedId(null);
      return;
    }
    const id = new URLSearchParams(window.location.search).get('job');
    setSelectedId(id);
  }, []);

  /**
   * Phones: an open drawer or sheet gets its own history entry, so the Back button or gesture closes it
   * instead of leaving the site. Closing it any other way removes that entry again.
   */
  const overlayOpen = drawerOpen || filtersOpen || (phone && popover !== null);
  const overlayEntry = useRef(false);
  useEffect(() => {
    if (overlayOpen && !overlayEntry.current) {
      overlayEntry.current = true;
      window.history.pushState({ ajOverlay: true }, '');
    } else if (!overlayOpen && overlayEntry.current) {
      overlayEntry.current = false;
      if (window.history.state?.ajOverlay) window.history.back();
    }
  }, [overlayOpen]);

  useEffect(() => {
    const onPop = () => {
      syncFromUrl();
      if (overlayEntry.current && !window.history.state?.ajOverlay) {
        overlayEntry.current = false;
        setDrawerOpen(false);
        setFiltersOpen(false);
        setPopover(null);
      }
    };
    syncFromUrl();
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, [syncFromUrl]);

  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(null), 1800);
    return () => clearTimeout(t);
  }, [toast]);

  useEffect(() => {
    if (!popover) return;
    const close = (e: MouseEvent) => {
      if (pillsRef.current && !pillsRef.current.contains(e.target as Node)) setPopover(null);
    };
    document.addEventListener('mousedown', close);
    return () => document.removeEventListener('mousedown', close);
  }, [popover]);

  useEffect(() => {
    if (!dragging) return;
    const move = (e: PointerEvent) => {
      const box = mainRef.current?.getBoundingClientRect();
      if (!box) return;
      setSplit(Math.min(68, Math.max(42, ((e.clientX - box.left) / box.width) * 100)));
    };
    const up = () => setDragging(false);
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
    return () => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
    };
  }, [dragging, setSplit]);

  /**
   * Opening a job keeps the home address (`/?job=…`) so refresh stays on the list+panel.
   * Share and Read more use the canonical `/jobs/…` leaf (growth decision 7, amended 4 Dec 2026).
   */
  const openJob = (id: string) => {
    const url = `${HOME}?job=${encodeURIComponent(id)}`;
    if (selectedId) window.history.replaceState({ ...window.history.state, ajJob: true }, '', url);
    else window.history.pushState({ ajJob: true }, '', url);
    setSelectedId(id);
    const job =
      listJobs.find((j) => j.id === id) ??
      knownJobs.find((j) => j.id === id) ??
      savedJobs.find((j) => j.id === id);
    if (job) {
      setRecent(
        pushRecent(readRecent(), {
          type: 'job',
          id: job.id,
          title: job.title,
          org: job.org,
          href: jobPath(job.title, job.id),
          at: Date.now(),
        }),
      );
    }
  };
  const closeJob = () => {
    setSelectedId(null);
    if (window.history.state?.ajJob) window.history.back();
    else window.history.replaceState({ ...window.history.state }, '', HOME);
  };
  const toggleIn = (list: string[], set: (v: string[]) => void, id: string, added: string, removed: string) => {
    const has = list.includes(id);
    set(has ? list.filter((s) => s !== id) : [...list, id]);
    setToast(has ? removed : added);
  };
  const toggleSave = (id: string) => toggleIn(saved, setSaved, id, 'Saved on this device', 'Removed from saved');
  type Skip = PopoverKey | Facet | 'day';
  /** Client match — Saved view only (small known set). Browse uses server discovery. */
  const matches = (j: JobF, skip?: Skip) =>
    (view !== 'saved' || saved.includes(j.id)) &&
    (skip === 'sector' || sectors.length === 0 || j.facts.sectors.some((s) => sectors.includes(s))) &&
    (skip === 'org' || orgs.length === 0 || orgs.includes(j.org)) &&
    (skip === 'country' || countries.length === 0 || countries.includes(countryFilterKey(j))) &&
    (skip === 'deadline' || deadlines.length === 0 || deadlines.some((d) => matchesDeadline(j, d))) &&
    FACETS.every((f) => skip === f || picks[f].length === 0 || picks[f].includes(facetValue(j, f))) &&
    (skip === 'day' || !day || j.deadline === day) &&
    matchesText(j, committedText) &&
    jobMatchesTokens(j, committedMentions ?? []);
  const togglePick = (f: Facet, v: string) =>
    setPicks((prev) => ({ ...prev, [f]: prev[f].includes(v) ? prev[f].filter((x) => x !== v) : [...prev[f], v] }));

  const filtered =
    view === 'saved' ? savedJobs.filter((j) => matches(j)) : listJobs;
  const list = view === 'saved' ? recommendedOrder(filtered) : listJobs;

  // Progressive list paint: cut Style/Layout TBT from hydrating ~100 rich rows at once.
  const listRevealKey = `${view}:${JSON.stringify(discoveryQuery)}`;
  const revealAllRows =
    expandedListKey === listRevealKey || expandedListKey === '__seed-first-page__';
  useEffect(() => {
    listRevealKeyRef.current = listRevealKey;
  }, [listRevealKey]);
  useEffect(() => {
    if (load !== 'ready' || revealAllRows || list.length <= INTERACTIVE_LIST_FIRST) return;
    return scheduleIdle(() => setExpandedListKey(listRevealKey), {
      timeout: 1500,
      fallbackMs: 250,
    });
  }, [load, revealAllRows, list.length, listRevealKey]);
  const visibleList =
    revealAllRows || list.length <= INTERACTIVE_LIST_FIRST
      ? list
      : list.slice(0, INTERACTIVE_LIST_FIRST);

  /** Header “N open roles” is the unfiltered open set; filtered totals stay on pills / Show N. */
  const openRoleCount =
    view === 'saved' ? filtered.length : openCount != null ? openCount : matchTotal > 0 ? matchTotal : null;
  const selected =
    listJobs.find((j) => j.id === selectedId) ??
    knownJobs.find((j) => j.id === selectedId) ??
    savedJobs.find((j) => j.id === selectedId) ??
    null;
  const selectedTitle = selected?.title ?? null;
  /** Saves of jobs that have since closed stay stored but are not counted, as they no longer show in Saved. */
  const savedCount = useMemo(() => {
    const open = new Set(knownJobs.map((j) => j.id));
    return saved.filter((id) => open.has(id)).length;
  }, [knownJobs, saved]);

  // Shared `/?job=` link: if the card is not on the current page, resolve via public job API
  // before treating it as closed (UX-11 page-sized list).
  useEffect(() => {
    if (load !== 'ready' || !selectedId || selected) return;
    let cancelled = false;
    void (async () => {
      const result = await loadPublicJob(selectedId, { origin: '', timeoutMs: 15_000 });
      if (cancelled) return;
      if (result.kind === 'ok' && result.lifecycle === 'open') {
        rememberJob({
          id: result.job.id,
          title: result.job.title,
          org: result.job.org,
          location: result.job.location,
          country_iso: result.job.country_iso,
          is_remote: result.job.is_remote,
          deadline: result.job.deadline,
          apply_url: result.job.apply_url,
          last_seen_at: result.job.last_seen_at,
          listed_on: result.job.listed_on,
          roster_like: result.job.roster_like,
          facts: result.job.facts,
        });
        return;
      }
      if (result.kind === 'error') {
        // Network / cold backend: keep the id; do not claim the job is closed.
        return;
      }
      setSelectedId(null);
      window.history.replaceState({ ...window.history.state }, '', HOME);
      setToast('That job is no longer open');
    })();
    return () => {
      cancelled = true;
    };
  }, [load, selectedId, selected, rememberJob]);

  const [teaserById, setTeaserById] = useState<Record<string, string>>({});
  const [teaserLoadingId, setTeaserLoadingId] = useState<string | null>(null);

  useEffect(() => {
    if (!selectedId || !selected) return;
    if (teaserById[selectedId]) return;
    let cancelled = false;
    setTeaserLoadingId(selectedId);
    void (async () => {
      const result = await loadPublicJob(selectedId, { origin: '', timeoutMs: 15_000 });
      if (cancelled) return;
      const fallback = factualDescription({
        title: selected.title,
        org: selected.org,
        location: selected.location,
        is_remote: selected.is_remote === true,
      });
      const text =
        result.kind === 'ok'
          ? roleDecisionBlurb(
              {
                title: result.job.title,
                org: result.job.org,
                location: result.job.location,
                is_remote: result.job.is_remote,
                description: result.job.description,
                salary_range_text: result.job.salary_range_text,
              },
              fallback,
            )
          : fallback;
      setTeaserById((prev) => (prev[selectedId] ? prev : { ...prev, [selectedId]: text }));
      setTeaserLoadingId((cur) => (cur === selectedId ? null : cur));
    })();
    return () => {
      cancelled = true;
    };
  }, [selectedId, selected, teaserById]);

  useEffect(() => {
    if (!selectedTitle) return;
    const before = document.title;
    document.title = `${selectedTitle} | AidJobs`;
    return () => {
      document.title = before;
    };
  }, [selectedTitle]);
  const closingCount =
    view === 'saved'
      ? savedJobs.filter(
          (j) =>
            j.daysLeft !== null &&
            j.daysLeft <= SOON_DAYS &&
            (deadlines.length === 1 && deadlines[0] === 'soon' ? matches(j, 'day') : matches(j, 'deadline')),
        ).length
      : closingCountForDisplay({
          closingTotal,
          closingMetaReady,
          facetSoon: serverFacets.deadline?.soon,
          closingJobsLength: closingJobs.length,
        });

  const facetOrg = serverFacets.org ?? {};
  const facetCountry = serverFacets.country ?? {};
  const facetDeadline = serverFacets.deadline ?? {};
  const facetWork = serverFacets.work ?? {};
  const allOrgNames = Object.keys(facetOrg);
  const orgOptions =
    view === 'saved'
      ? countBy(
          savedJobs.filter((j) => matches(j, 'org')),
          (j) => j.org,
        ).map(([k, n]) => ({
          key: k,
          label: displayOrg(k),
          count: n,
          lead: <OrgMark name={k} size={18} />,
          href: n > 0 ? orgLandingPath(k, allOrgNames) : undefined,
        }))
      : Object.entries(facetOrg)
          .filter(([, n]) => n > 0)
          .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
          .map(([k, n]) => ({
            key: k,
            label: displayOrg(k),
            count: n,
            lead: <OrgMark name={k} size={18} />,
            href: n > 0 ? orgLandingPath(k, allOrgNames) : undefined,
          }));
  for (const k of orgs) {
    if (!orgOptions.some((o) => o.key === k)) {
      orgOptions.push({ key: k, label: displayOrg(k), count: 0, lead: <OrgMark name={k} size={18} />, href: undefined });
    }
  }
  const globalRosterCount =
    view === 'saved'
      ? savedJobs.filter((j) => matches(j, 'country') && j.iso === null && j.locationScope === 'global_roster').length
      : facetCountry[GLOBAL_ROSTER] ?? 0;
  const otherPlacesCount =
    view === 'saved'
      ? savedJobs.filter((j) => matches(j, 'country') && j.iso === null && j.locationScope === 'other_places').length
      : facetCountry[OTHER_PLACES] ?? 0;
  const noCountry =
    view === 'saved'
      ? savedJobs.filter((j) => matches(j, 'country') && j.iso === null && j.locationScope === 'unlisted').length
      : facetCountry[NONE] ?? 0;
  // Place buckets only (no Remote place bucket). Global/Roster first, then countries, then catch-alls.
  // Remote discoverability uses a Work style shortcut in the Country panel (same modality count).
  const rosterOption =
    globalRosterCount > 0 || countries.includes(GLOBAL_ROSTER)
      ? {
          key: GLOBAL_ROSTER,
          label: 'Global / Roster',
          count: globalRosterCount,
          lead: <Globe size={14} strokeWidth={1.8} className="aj-faint" aria-hidden />,
        }
      : null;
  const countryIsoEntries =
    view === 'saved'
      ? countBy(
          savedJobs.filter((j) => matches(j, 'country') && j.iso),
          (j) => j.iso as string,
        )
      : Object.entries(facetCountry)
          .filter(([k, n]) => n > 0 && !k.startsWith('__'))
          .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
  const countryPlaceOptions = [
    ...countryIsoEntries.map(([k, n]) => ({
      key: k,
      label: countryName(k) ?? k,
      count: n,
      lead: <Flag iso={k} title={countryName(k)} />,
      href: n > 0 ? pathFor('country', countryLandingSlug(k)) : undefined,
    })),
    ...(otherPlacesCount > 0 || countries.includes(OTHER_PLACES)
      ? [{ key: OTHER_PLACES, label: 'Other places', count: otherPlacesCount, lead: <MapPin size={14} strokeWidth={1.8} className="aj-faint" aria-hidden /> }]
      : []),
    ...(noCountry > 0 || countries.includes(NONE)
      ? [{ key: NONE, label: 'Country not listed', count: noCountry, lead: <CircleDashed size={14} strokeWidth={1.8} className="aj-faint" aria-hidden /> }]
      : []),
  ];
  for (const k of countries) {
    if (k !== NONE && k !== GLOBAL_ROSTER && k !== OTHER_PLACES && !countryPlaceOptions.some((o) => o.key === k)) {
      countryPlaceOptions.push({ key: k, label: countryName(k) ?? k, count: 0, lead: <Flag iso={k} title={countryName(k)} /> });
    }
  }
  const workRemoteCount =
    view === 'saved'
      ? savedJobs.filter((j) => matches(j, 'work') && isRemoteModality(j)).length
      : facetWork.Remote ?? 0;
  const workRemoteOn = picks.work.includes('Remote');
  const deadlineOptions = (Object.keys(DEADLINE_LABELS) as DeadlineFilter[])
    .map((k) => ({
      key: k,
      label: DEADLINE_LABELS[k],
      count:
        view === 'saved'
          ? savedJobs.filter((j) => matches(j, 'deadline') && matchesDeadline(j, k)).length
          : facetDeadline[k] ?? 0,
    }))
    .filter((o) => o.count > 0 || deadlines.includes(o.key));

  const pickCount = FACETS.reduce((n, f) => n + picks[f].length, 0);
  const composerActive = !!(committedText || (committedMentions?.length ?? 0));
  const anyFilter = !!(
    sectors.length ||
    orgs.length ||
    countries.length ||
    deadlines.length ||
    pickCount ||
    day ||
    composerActive ||
    view !== 'all'
  );
  const closingView = deadlines.length === 1 && deadlines[0] === 'soon';
  const setClosingView = (on: boolean) => {
    setDeadlines(on ? ['soon'] : []);
    setDay(null);
  };
  const clearAll = () => {
    setDay(null);
    setOrgs([]);
    setCountries([]);
    setDeadlines([]);
    setPicks(NO_PICKS);
    setSectors([]);
    setComposerDraft(emptyDraft());
    setComposerCommitted(null);
    setView('all');
  };

  /**
   * One menu section per facet: positive values by count; choices combinable.
   * Package D: omit Not stated; optional clear row with full matching count (active when
   * this facet has no picks). Clear label is facet-specific (Contract: All open roles;
   * Level: Any level). Open to: International candidates only (Work style style).
   * Work style (D-slice) / Advert language (B2): omit Not stated; leave unselected for any.
   */
  const facetSection = (
    f: Facet,
    title: string,
    icon: ReactNode,
    hint: string,
    labelOf: (v: string) => string,
    iconOf: (v: string) => ReactNode,
    order?: string[],
    omitNone = false,
    /** Package D clear row with the full matching count; label via clearRowLabel. */
    allOpenRoles = false,
    clearRowLabel: string = ALL_OPEN_ROLES_LABEL,
    digraph?: string,
  ): MenuSection => {
    const apiKey = f === 'openTo' ? 'open_to' : f;
    const counts = new Map<string, number>();
    if (view === 'saved') {
      const matching = savedJobs.filter((x) => matches(x, f));
      for (const j of matching) {
        const v = facetValue(j, f);
        if (omitNone && v === NONE) continue;
        counts.set(v, (counts.get(v) ?? 0) + 1);
      }
    } else {
      for (const [v, n] of Object.entries(serverFacets[apiKey] ?? {})) {
        if (omitNone && v === NONE) continue;
        if (n > 0) counts.set(v, n);
      }
    }
    for (const v of picks[f]) {
      if (omitNone && v === NONE) continue;
      if (!counts.has(v)) counts.set(v, 0);
    }
    // Clear row = total with this facet skipped (backend skip-self sums), not matchTotal
    // which still applies the facet's own picks.
    const matchingCount =
      view === 'saved'
        ? savedJobs.filter((x) => matches(x, f)).length
        : Object.values(serverFacets[apiKey] ?? {}).reduce(
            (a, n) => a + (typeof n === 'number' ? n : 0),
            0,
          );
    const rank = (v: string) => (order ? order.indexOf(v) : -(counts.get(v) ?? 0));
    const keys = [...counts.keys()].sort((a, b) => Number(a === NONE) - Number(b === NONE) || rank(a) - rank(b));
    const typeEntries = keys.map((v) => ({
      key: `${f}-${v}`,
      label: v === NONE ? 'Not stated' : labelOf(v),
      icon: v === NONE ? <CircleDashed size={15} strokeWidth={1.8} /> : iconOf(v),
      count: counts.get(v) ?? 0,
      active: picks[f].includes(v),
      onSelect: () => togglePick(f, v),
    }));
    const entries = allOpenRoles
      ? [
          {
            key: `${f}-all-open-roles`,
            label: clearRowLabel,
            icon: <Briefcase size={15} strokeWidth={1.8} />,
            count: matchingCount,
            active: picks[f].length === 0,
            onSelect: () => setPicks((prev) => ({ ...prev, [f]: [] })),
          },
          ...typeEntries,
        ]
      : typeEntries;
    return {
      title,
      icon,
      digraph,
      hint,
      entries,
    };
  };
  const inSaved = view === 'saved';

  const primary: MenuEntry[] = [
    {
      key: 'all',
      label: 'All open roles',
      icon: <Briefcase size={15} strokeWidth={1.8} />,
      digraph: MENU_DIGRAPHS.allOpenJobs,
      count: openCount ?? matchTotal,
      active: view === 'all' && !anyFilter,
      onSelect: clearAll,
    },
    {
      key: 'saved',
      label: 'Saved',
      icon: <Bookmark size={15} strokeWidth={1.8} />,
      digraph: MENU_DIGRAPHS.saved,
      count: savedCount,
      active: inSaved,
      onSelect: () => setView(inSaved ? 'all' : 'saved'),
    },
  ];
  const facetSections: MenuSection[] = [
    facetSection(
      'contract',
      'Contract',
      <FileSignature size={15} strokeWidth={1.8} />,
      CONTRACT_SECTION_HINT,
      (v) => (v === 'Consultancy' ? 'Consultancies' : v === 'Internship' ? 'Internships' : v === 'Fellowship' ? 'Fellowships' : v),
      (v) => CONTRACT_ICONS[v as Contract],
      undefined,
      true,
      true,
      ALL_OPEN_ROLES_LABEL,
      MENU_DIGRAPHS.contract,
    ),
    facetSection(
      'level',
      'Level',
      <Layers size={15} strokeWidth={1.8} />,
      LEVEL_SECTION_HINT,
      (v) => v,
      (v) => LEVEL_ICONS[v] ?? <Layers size={15} strokeWidth={1.8} />,
      [...LEVELS],
      true,
      true,
      ANY_LEVEL_LABEL,
      MENU_DIGRAPHS.level,
    ),
    facetSection(
      'openTo',
      'Open to',
      <Users size={15} strokeWidth={1.8} />,
      OPEN_TO_SECTION_HINT,
      () => 'International candidates',
      () => <Users size={15} strokeWidth={1.8} />,
      undefined,
      true,
      false,
      ALL_OPEN_ROLES_LABEL,
      MENU_DIGRAPHS.openTo,
    ),
    facetSection(
      'work',
      'Work style',
      <House size={15} strokeWidth={1.8} />,
      WORK_SECTION_HINT,
      () => WORK_STYLE_REMOTE_LABEL,
      () => <House size={15} strokeWidth={1.8} />,
      undefined,
      true,
      false,
      ALL_OPEN_ROLES_LABEL,
      MENU_DIGRAPHS.workStyle,
    ),
    facetSection(
      'language',
      'Advert language',
      <Languages size={15} strokeWidth={1.8} />,
      LANGUAGE_SECTION_HINT,
      (v) => v,
      (v) =>
        LANGUAGE_MARKS[v] ? (
          <LanguageMark letters={LANGUAGE_MARKS[v]} />
        ) : (
          <Languages size={15} strokeWidth={1.8} />
        ),
      undefined,
      true,
      false,
      ALL_OPEN_ROLES_LABEL,
      MENU_DIGRAPHS.advertLanguage,
    ),
  ].filter((s) => s.entries.length > 0);

  // UX-32: catalogue browse left for the composer (PR 2). Title-fact facets: desktop rail + phone Filters sheet.

  const sectorCounts = new Map<string, number>();
  if (view === 'saved') {
    for (const j of savedJobs.filter((x) => matches(x, 'sector'))) {
      for (const s of j.facts.sectors) sectorCounts.set(s, (sectorCounts.get(s) ?? 0) + 1);
    }
  } else {
    for (const [s, n] of Object.entries(serverFacets.sector ?? {})) {
      if (n > 0) sectorCounts.set(s, n);
    }
  }
  for (const s of sectors) if (!sectorCounts.has(s)) sectorCounts.set(s, 0);
  const sectorOptions = [...sectorCounts.entries()]
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
    .map(([s, n]) => {
      const sdg = SECTOR_SDG[s];
      return {
        key: s,
        label: sdg ? `${s} · SDG ${sdg.goal}` : s,
        count: n,
        lead: (
          <span className="aj-sdg-dot" style={{ background: sdg ? sdg.colour : 'var(--hair)', width: 10, height: 10 }} aria-hidden />
        ),
        href: n > 0 ? pathFor('sector', slugifyLabel(s)) : undefined,
      };
    });
  const summarise = (keys: string[], nameOf: (k: string) => string, plural: string) =>
    keys.length === 0 ? null : keys.length === 1 ? nameOf(keys[0]) : `${keys.length} ${plural}`;
  const toggler =
    <T extends string>(set: Dispatch<SetStateAction<T[]>>) =>
    (k: string) =>
      set((prev) => (prev.includes(k as T) ? prev.filter((x) => x !== k) : [...prev, k as T]));
  /** Desktop pills dismiss after a pick; phone sheets stay open until Done. */
  const pickFromPill =
    (apply: (key: string) => void) =>
    (key: string) => {
      apply(key);
      if (!phone) setPopover(null);
    };
  const pillProps = (key: PopoverKey) => ({
    open: popover === key,
    onOpen: () => setPopover(popover === key ? null : key),
    resultCount: view === 'saved' ? filtered.length : load === 'loading' || listStale ? undefined : matchTotal,
  });

  const pills = (
    <div ref={pillsRef} className="aj-no-scrollbar flex items-center gap-2 overflow-x-auto pb-1 lg:flex-wrap lg:overflow-visible">
      <span className="shrink-0 lg:hidden">
        <button
          type="button"
          className="aj-pill"
          data-active={pickCount > 0}
          onClick={() => {
            setPopover(null);
            setFiltersOpen(true);
          }}
          aria-label={pickCount ? `Filters, ${pickCount} selected` : 'Filters'}
        >
          <SlidersHorizontal size={13} strokeWidth={1.8} />
          Filters
          {pickCount > 0 && <span className="aj-badge">{pickCount}</span>}
        </button>
      </span>
      <FilterPill
        label="Sector"
        icon={<Target size={13} strokeWidth={1.8} />}
        value={summarise(sectors, (s) => s, 'sectors')}
        onClear={() => setSectors([])}
        tall
        {...pillProps('sector')}
      >
        <OptionList
          options={sectorOptions}
          selected={sectors}
          searchable
          placeholder="Find a sector"
          onPick={pickFromPill(toggler(setSectors))}
        />
      </FilterPill>
      <FilterPill
        label="Organisation"
        icon={<Briefcase size={13} strokeWidth={1.8} />}
        value={summarise(orgs, displayOrg, 'organisations')}
        onClear={() => setOrgs([])}
        tall
        {...pillProps('org')}
      >
        <OptionList
          options={orgOptions}
          selected={orgs}
          searchable
          placeholder="Find an organisation"
          onPick={pickFromPill(toggler(setOrgs))}
        />
      </FilterPill>
      <FilterPill
        label="Country"
        icon={<MapPin size={13} strokeWidth={1.8} />}
        value={summarise(
          countries,
          (k) =>
            k === GLOBAL_ROSTER
              ? 'Global / Roster'
              : k === OTHER_PLACES
                ? 'Other places'
                : k === NONE
                  ? 'Country not listed'
                  : countryName(k) ?? k,
          'countries',
        )}
        onClear={() => setCountries([])}
        tall
        {...pillProps('country')}
      >
        {rosterOption && (
          <div className="shrink-0" role="listbox" aria-label="Global or roster places" aria-multiselectable>
            <button
              type="button"
              className="aj-option"
              data-active={countries.includes(GLOBAL_ROSTER)}
              onClick={() => pickFromPill(toggler(setCountries))(GLOBAL_ROSTER)}
              role="option"
              aria-selected={countries.includes(GLOBAL_ROSTER)}
            >
              {rosterOption.lead}
              <span className="min-w-0 flex-1 truncate">{rosterOption.label}</span>
              <span className="aj-faint" style={{ fontVariantNumeric: 'tabular-nums' }}>
                {rosterOption.count}
              </span>
              <span className="flex w-[14px] shrink-0 justify-center">
                {countries.includes(GLOBAL_ROSTER) && <Check size={14} strokeWidth={2.2} style={{ color: 'var(--sage-7)' }} />}
              </span>
            </button>
          </div>
        )}
        {workRemoteCount > 0 || workRemoteOn ? (
          <div className="shrink-0" role="group" aria-label="Work style remote shortcut">
            <button
              type="button"
              className="aj-option"
              data-active={workRemoteOn}
              onClick={() =>
                pickFromPill((k) => togglePick('work', k))('Remote')
              }
              aria-pressed={workRemoteOn}
              aria-label={`${WORK_STYLE_REMOTE_LABEL}, ${workRemoteCount}. Same as Work style.`}
            >
              <House size={14} strokeWidth={1.8} className="aj-faint" aria-hidden />
              <span className="min-w-0 flex-1 truncate">{WORK_STYLE_REMOTE_LABEL}</span>
              <span className="aj-faint" style={{ fontVariantNumeric: 'tabular-nums' }}>
                {workRemoteCount}
              </span>
              <span className="flex w-[14px] shrink-0 justify-center">
                {workRemoteOn && <Check size={14} strokeWidth={2.2} style={{ color: 'var(--sage-7)' }} />}
              </span>
            </button>
          </div>
        ) : null}
        <OptionList
          options={countryPlaceOptions}
          selected={countries}
          searchable
          placeholder="Find a country"
          onPick={pickFromPill(toggler(setCountries))}
        />
      </FilterPill>
      <FilterPill
        label="Deadline"
        icon={<Clock size={13} strokeWidth={1.8} />}
        value={summarise(deadlines, (k) => DEADLINE_LABELS[k as DeadlineFilter], 'deadline ranges')}
        onClear={() => {
          setDeadlines([]);
          setDay(null);
        }}
        {...pillProps('deadline')}
      >
        <OptionList
          options={deadlineOptions}
          selected={deadlines}
          onPick={pickFromPill((k) => {
            toggler(setDeadlines)(k);
            setDay(null);
          })}
        />
      </FilterPill>
      {anyFilter && (
        <button type="button" className="aj-pill shrink-0" style={{ border: 'none', background: 'transparent' }} onClick={clearAll}>
          Clear all
        </button>
      )}
    </div>
  );

  const promoteCatalogue = () => {
    const orgFacet = serverFacets.org ?? {};
    return {
      orgs: Object.keys(orgFacet)
        .filter((k) => k && !k.startsWith('__'))
        .map((key) => ({ key, label: key })),
    };
  };
  const onComposerCommit = () => {
    const snap = commitPromotedSnapshot(composerDraft, promoteCatalogue());
    // Keep the order the visitor typed (`free text @Nigeria` stays that way), not mentions first.
    setComposerDraft(draftAfterCommit(composerDraft, snap));
    setComposerCommitted(snap);
    const searchRow = recentFromCommit(snap);
    if (searchRow) setRecent(pushRecent(readRecent(), searchRow));
  };
  const onComposerClear = () => {
    setComposerDraft(emptyDraft());
    setComposerCommitted(null);
  };
  const onRecentSelect = (item: RecentItem) => {
    if (item.type === 'landing') {
      router.push(item.path);
      return;
    }
    if (item.type === 'job') {
      // Always the home detail panel (not the /jobs/… leaf).
      openJob(item.id);
      return;
    }
    // Recent search = that snapshot alone (not leftover pills).
    setOrgs([]);
    setCountries([]);
    setDeadlines([]);
    setPicks(NO_PICKS);
    setSectors([]);
    setDay(null);
    const raw = commitFromRecentSearch(item);
    const snap = promoteCommitSnapshot(raw, promoteCatalogue());
    setComposerDraft(draftFromSnapshot(snap));
    setComposerCommitted(snap);
    setView('all');
    const cleanedRow = recentFromCommit(snap);
    setRecent(pushRecent(readRecent(), cleanedRow ?? { ...item, at: Date.now() }));
  };
  const onRecentRemove = (item: RecentItem) => {
    setRecent(removeRecent(readRecent(), item));
  };
  const onRecentToggleSave = (item: RecentItem) => {
    if (item.type !== 'job') return;
    toggleSave(item.id);
  };
  const searchBox = (grow: 'up' | 'down') => (
    <div className="min-w-0 flex-1">
      {/* A11 cue once on desktop composer; mobile uses placeholder + aria-label. */}
      {grow === 'down' ? (
        <p className="aj-muted m-0 mb-1" style={{ fontSize: 11, letterSpacing: '0.02em' }}>
          Search with AI
        </p>
      ) : null}
      <Composer
        catalog={composerCatalog}
        activeFacets={serverFacets}
        draft={composerDraft}
        committed={composerCommitted}
        onDraftChange={setComposerDraft}
        onCommit={onComposerCommit}
        onClear={onComposerClear}
        grow={grow}
      />
    </div>
  );

  const sameOrg = selected
    ? (serverFacets.org?.[selected.org] != null
        ? Math.max(0, (serverFacets.org[selected.org] ?? 1) - 1)
        : knownJobs.filter((j) => j.org === selected.org && j.id !== selected.id).length)
    : 0;
  const sameCountry = selected?.iso
    ? (serverFacets.country?.[selected.iso] != null
        ? Math.max(0, (serverFacets.country[selected.iso] ?? 1) - 1)
        : knownJobs.filter((j) => j.iso === selected.iso && j.id !== selected.id).length)
    : 0;
  const detail = selected ? (
    <JobDetail
      job={selected}
      saved={saved.includes(selected.id)}
      sameOrg={sameOrg}
      sameCountry={sameCountry}
      similar={similarJobs(selected, knownJobs)}
      teaser={teaserById[selected.id] ?? null}
      teaserLoading={teaserLoadingId === selected.id && !teaserById[selected.id]}
      leafHref={jobPath(selected.title, selected.id)}
      onOpenJob={openJob}
      onToggleSave={() => toggleSave(selected.id)}
      onClose={closeJob}
      onPickOrg={() => {
        setOrgs([selected.org]);
        closeJob();
      }}
      onPickCountry={() => {
        setCountries(selected.iso ? [selected.iso] : []);
        closeJob();
      }}
      onToast={setToast}
    />
  ) : null;

  const heading = inSaved ? (
    'Saved jobs'
  ) : (
    <>
      <span className="lg:hidden">AI hiring platform for nonprofit jobs</span>
      <span className="hidden lg:inline">AI hiring platform for nonprofit jobs</span>
    </>
  );
  const emptyHint =
    view === 'saved'
      ? 'Save a job with the bookmark and it appears here.'
      : composerActive &&
          (sectors.length || orgs.length || countries.length || deadlines.length || day || pickCount)
        ? 'Your search and filters do not overlap. Clear the search or a filter and try again.'
        : 'Try fewer filters, or clear the search.';

  return (
    <div className="flex h-full">
      <SideMenu
        primary={primary}
        sections={facetSections}
        drawerSections={[]}
        recent={parseRecent(recent)}
        onRecentSelect={onRecentSelect}
        onRecentRemove={onRecentRemove}
        onRecentToggleSave={onRecentToggleSave}
        savedIds={saved}
        drawerOpen={drawerOpen}
        onCloseDrawer={() => setDrawerOpen(false)}
        homeHref={HOME}
      />

      <div ref={mainRef} className="flex min-w-0 flex-1" style={{ ['--split' as string]: `${split}%` }}>
        <section className="flex h-full w-full min-w-0 shrink-0 flex-col lg:w-[var(--split)] lg:min-w-[400px]" aria-label="Jobs">
          <div className="lg:hidden">
            <div className="aj-collapse" data-hidden={compact}>
              <div>
                <div className="flex items-center justify-between px-4 pt-3">
                  <Link href={HOME} className="flex items-center gap-2" aria-label="AidJobs home" style={{ color: 'var(--text)', textDecoration: 'none' }}>
                    <AidJobsLogo starSize={22} wordmarkSize={18} />
                  </Link>
                  <button
                    type="button"
                    className="aj-icon-btn relative"
                    data-active={inSaved}
                    onClick={() => setView(inSaved ? 'all' : 'saved')}
                    aria-label={`Saved jobs, ${savedCount}`}
                    aria-pressed={inSaved}
                  >
                    <Bookmark size={16} strokeWidth={1.8} />
                    {savedCount > 0 && <span className="aj-badge aj-badge-corner">{savedCount}</span>}
                  </button>
                </div>
              </div>
            </div>
          </div>
          <div className="shrink-0 px-4 pb-2 pt-1 lg:px-6 lg:pt-6">
            <div className="aj-collapse" data-hidden={compact && phone}>
              <div>
                <h1 className="aj-display aj-h1" style={{ margin: 0 }}>
                  {heading}
                </h1>
                {!inSaved ? (
                  <p className="aj-muted m-0 mt-1" style={{ maxWidth: '42rem', fontSize: 13, lineHeight: 1.45 }}>
                    Discover nonprofit jobs, jobs in charities, foundations, community organisations and international
                    development.
                  </p>
                ) : null}
              </div>
            </div>
            <div className="aj-muted mt-1 flex items-center gap-x-2">
              {openRoleCount !== null && (load === 'ready' || openCount !== null || view === 'saved') && (
                <span className="shrink-0">
                  <strong style={{ color: 'var(--text)', fontWeight: 650 }}>{openRoleCount}</strong>{' '}
                  {view === 'saved'
                    ? openRoleCount === 1
                      ? 'saved job'
                      : 'saved jobs'
                    : openRoleCount === 1
                      ? 'open role'
                      : 'open roles'}
                  {view !== 'saved' && orgCatalogCount > 0 ? (
                    <>
                      <span className="aj-faint"> · </span>
                      <strong style={{ color: 'var(--text)', fontWeight: 650 }}>{orgCatalogCount}</strong>{' '}
                      {orgCatalogCount === 1 ? 'organisation' : 'organisations'}
                    </>
                  ) : null}
                </span>
              )}
              {view === 'all' && closingCount > 0 && !closingPending && !closingView && (
                <span className="hidden items-center gap-2 lg:inline-flex">
                  <span className="aj-faint">·</span>
                  <button
                    type="button"
                    style={{ border: 'none', background: 'transparent', padding: 0, color: 'var(--amber)', cursor: 'pointer' }}
                    onClick={() => setClosingView(true)}
                  >
                    {closingCount} close within {SOON_DAYS} days
                  </button>
                </span>
              )}
            </div>
            {view === 'all' && (
              <div className="mt-3 lg:hidden">
                <div className="aj-switch" role="radiogroup" aria-label="Which jobs to show">
                  <button type="button" role="radio" aria-checked={!closingView} data-active={!closingView} onClick={() => setClosingView(false)}>
                    All jobs
                  </button>
                  <button type="button" role="radio" aria-checked={closingView} data-active={closingView} onClick={() => setClosingView(true)}>
                    <Clock size={13} strokeWidth={2} />
                    Closing in {SOON_DAYS} days
                    <span className="aj-switch-count">{closingPending ? '…' : closingCount}</span>
                  </button>
                </div>
              </div>
            )}
            {closingView && (
              <div className="mt-2 lg:hidden">
                <DayStrip
                  groups={
                    view === 'saved'
                      ? (() => {
                          const m = new Map<string, DayGroup>();
                          for (const j of filtered) {
                            if (!j.deadline || j.daysLeft === null || j.daysLeft > SOON_DAYS) continue;
                            const g = m.get(j.deadline) ?? {
                              date: j.deadline,
                              count: 0,
                              daysLeft: j.daysLeft,
                            };
                            g.count += 1;
                            m.set(j.deadline, g);
                          }
                          return [...m.values()].sort((a, b) => a.daysLeft - b.daysLeft);
                        })()
                      : closingDayGroups
                  }
                  value={day}
                  onChange={setDay}
                />
              </div>
            )}
            <div id="aidjobs-search" className="mt-3 hidden scroll-mt-4 items-center gap-2 lg:flex">
              {searchBox('down')}
            </div>
            <div className="mt-3">{pills}</div>
          </div>
          <div className="aj-scroll flex-1 px-2 pb-28 lg:px-4 lg:pb-4" onScroll={onListScroll}>
            {listStale && list.length > 0 && (
              <div className="flex items-center gap-2 px-3 py-2" role="status">
                <span className="aj-muted">Updating results…</span>
              </div>
            )}
            {list.length > 0 ? (
              <div
                className="aj-interactive-list"
                aria-busy={listStale || undefined}
                style={listStale ? { opacity: 0.45, pointerEvents: 'none' } : undefined}
              >
                {visibleList.map((j) => (
                  <JobRow
                    key={j.id}
                    job={j}
                    active={j.id === selectedId}
                    saved={saved.includes(j.id)}
                    onOpen={() => openJob(j.id)}
                    onToggleSave={() => toggleSave(j.id)}
                  />
                ))}
                {hasMore && view !== 'saved' && (
                  <div className="flex justify-center py-3">
                    <button
                      type="button"
                      className="aj-pill"
                      disabled={loadingMore}
                      onClick={loadMore}
                    >
                      {loadingMore ? 'Loading…' : 'Load more'}
                    </button>
                  </div>
                )}
              </div>
            ) : load === 'ready' && !listStale ? (
              <div className="flex flex-col items-start gap-2 px-3 py-8">
                <span className="aj-title">No jobs match</span>
                <span className="aj-muted">{emptyHint}</span>
                {anyFilter && (
                  <button type="button" className="aj-pill" onClick={clearAll}>
                    Show all jobs
                  </button>
                )}
              </div>
            ) : null}
            {load !== 'ready' && !(listStale && list.length > 0) && (
              <LoadState state={load} onRetry={fetchJobs} />
            )}
          </div>
        </section>

        <div
          className="aj-divider hidden lg:block"
          data-dragging={dragging}
          onPointerDown={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          role="separator"
          aria-orientation="vertical"
          aria-label="Resize panes"
          title="Drag to resize"
        />
        <aside className="aj-scroll hidden h-full min-w-0 flex-1 overflow-x-hidden lg:block" style={{ padding: 20, minWidth: 280 }} aria-label="Job">
          <div
            className="aj-card"
            aria-busy={!detail && closingPending ? true : undefined}
            style={{
              padding: 20,
              ...(!detail && closingPending ? { opacity: 0.45, pointerEvents: 'none' as const } : null),
            }}
          >
            {detail ??
              (closingDayGroups.length > 0 || closingDayLoading ? (
                <ClosingSoon
                  groups={closingDayGroups}
                  jobs={closingJobs}
                  selectedDay={closingSelectedDay}
                  total={closingTotal}
                  loading={closingDayLoading}
                  onSelectDay={setClosingSelectedDay}
                  onOpen={openJob}
                />
              ) : canShowClosingSeedFallback({
                  closingEverSettled,
                  hasDayGroups: closingDayGroups.length > 0,
                  closingDayLoading,
                }) && closingFallback ? (
                closingFallback
              ) : (
                <ClosingSoon
                  groups={[]}
                  jobs={[]}
                  selectedDay={null}
                  total={0}
                  loading={false}
                  onSelectDay={setClosingSelectedDay}
                  onOpen={openJob}
                />
              ))}
          </div>
        </aside>
      </div>

      <div className="fixed inset-x-0 bottom-0 z-30 px-3 pb-[max(12px,env(safe-area-inset-bottom))] pt-2 lg:hidden" style={{ background: 'linear-gradient(to top, var(--page) 70%, transparent)' }}>
        <div className="aj-card flex items-end gap-2 p-1.5" style={{ borderRadius: 22 }}>
          <Tip label="Menu">
            <button type="button" className="aj-icon-btn shrink-0 mb-0.5" onClick={() => setDrawerOpen(true)} aria-label="Open menu">
              <Menu size={16} strokeWidth={1.8} />
            </button>
          </Tip>
          {searchBox('up')}
        </div>
      </div>

      {selected && (
        <JobSheet title={selected.title} onClose={closeJob}>
          {detail}
        </JobSheet>
      )}

      {filtersOpen && (
        <BottomSheet
          title="Filters"
          subtitle={pickCount ? `${pickCount} selected` : undefined}
          tall
          onClose={() => setFiltersOpen(false)}
          action={
            pickCount ? (
              <button type="button" className="aj-text-btn" onClick={() => setPicks(NO_PICKS)}>
                Clear
              </button>
            ) : undefined
          }
          footer={
            <button type="button" className="aj-ink-btn w-full justify-center" style={{ height: 44 }} onClick={() => setFiltersOpen(false)}>
              {view !== 'saved' && (listStale || load === 'loading')
                ? 'Show jobs'
                : (view === 'saved' ? filtered.length : matchTotal) === 0
                  ? 'No jobs match'
                  : `Show ${view === 'saved' ? filtered.length : matchTotal} ${(view === 'saved' ? filtered.length : matchTotal) === 1 ? 'job' : 'jobs'}`}
            </button>
          }
        >
          <div className="aj-scroll min-h-0 flex-1 px-1 pb-3">
            <p className="aj-faint" style={{ margin: '0 0 4px', fontSize: 12 }}>
              Leave a section blank for any; choose several to combine.
            </p>
            {facetSections.map((s) => (
              <section key={s.title} className="pt-3" aria-label={s.title}>
                <h3 className="aj-sheet-heading">
                  {s.icon}
                  {s.title}
                </h3>
                <div className="flex flex-wrap gap-2">
                  {s.entries.map((e) => (
                    <button key={e.key} type="button" className="aj-pill" data-active={e.active ? 'true' : 'false'} aria-pressed={!!e.active} onClick={e.onSelect}>
                      {e.label}
                      <span style={{ opacity: 0.6, fontVariantNumeric: 'tabular-nums' }}>{e.count}</span>
                    </button>
                  ))}
                </div>
              </section>
            ))}
          </div>
        </BottomSheet>
      )}


      {toast && (
        <div className="fixed bottom-24 left-1/2 z-50 -translate-x-1/2 lg:bottom-6" role="status">
          <span className="aj-chip" data-tone="sage" style={{ height: 30, padding: '0 14px', fontSize: 12 }}>
            {toast}
          </span>
        </div>
      )}
    </div>
  );
}
