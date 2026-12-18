'use client';

import {
  Bookmark,
  CalendarPlus,
  ExternalLink,
  Mail,
  Share2,
} from 'lucide-react';
import { useState } from 'react';
import { formatDate } from '@/lib/dates';
import { safeHttpUrl } from '@/lib/site/safeHttpUrl';
import Tip from '../Tip';
import { usePersistentState } from '../SiteRoot';

export type JobActionsJob = {
  id: string;
  title: string;
  org: string;
  apply_url: string;
  deadline: string | null;
  /** Rolling / open until filled when no deadline. */
  rolling?: boolean;
  /** Place line for email body (country, city, Remote…). */
  placeLabel?: string | null;
};

function icsFor(job: JobActionsJob, orgLabel: string, applyHref: string | null): string {
  const esc = (s: string) => s.replace(/\\/g, '\\\\').replace(/([,;])/g, '\\$1').replace(/\n/g, '\\n');
  const day = (job.deadline ?? '').replace(/-/g, '');
  const next = new Date(`${job.deadline}T00:00:00Z`);
  next.setUTCDate(next.getUTCDate() + 1);
  const end = next.toISOString().slice(0, 10).replace(/-/g, '');
  const stamp = new Date().toISOString().replace(/[-:]/g, '').replace(/\.\d+Z$/, 'Z');
  const lines = [
    'BEGIN:VCALENDAR',
    'VERSION:2.0',
    'PRODID:-//AidJobs//AidJobs//EN',
    'BEGIN:VEVENT',
    `UID:${job.id}@aidjobs.co`,
    `DTSTAMP:${stamp}`,
    `DTSTART;VALUE=DATE:${day}`,
    `DTEND;VALUE=DATE:${end}`,
    `SUMMARY:${esc(`Deadline: ${job.title} (${orgLabel})`)}`,
  ];
  if (applyHref) {
    lines.push(`DESCRIPTION:${esc(`Apply: ${applyHref}`)}`);
    lines.push(`URL:${applyHref}`);
  }
  lines.push(
    'BEGIN:VALARM',
    'TRIGGER:-P2D',
    'ACTION:DISPLAY',
    'DESCRIPTION:Application deadline in 2 days',
    'END:VALARM',
    'END:VEVENT',
    'END:VCALENDAR',
  );
  return lines.join('\r\n');
}

/**
 * Apply on its own row; Save / Calendar / Share / Email underneath.
 * Shared by the home panel and the job leaf so every job gets the same chrome.
 */
export default function JobActions({
  job,
  orgLabel,
  shareUrl,
  closed,
  saved: savedProp,
  onToggleSave,
  onToast,
}: {
  job: JobActionsJob;
  orgLabel: string;
  /** Absolute or path URL used for Share / copy (leaf URL). */
  shareUrl: string;
  closed?: boolean;
  saved?: boolean;
  onToggleSave?: () => void;
  onToast?: (msg: string) => void;
}) {
  const [savedIds, setSavedIds] = usePersistentState<string[]>('aidjobs.saved', []);
  const [localToast, setLocalToast] = useState<string | null>(null);
  const saved = savedProp ?? savedIds.includes(job.id);
  const applyHref = safeHttpUrl(job.apply_url);

  const toast = (msg: string) => {
    if (onToast) onToast(msg);
    else {
      setLocalToast(msg);
      window.setTimeout(() => setLocalToast(null), 2200);
    }
  };

  const toggleSave = () => {
    if (onToggleSave) {
      onToggleSave();
      return;
    }
    const next = savedIds.includes(job.id)
      ? savedIds.filter((id) => id !== job.id)
      : [...savedIds, job.id];
    setSavedIds(next);
    toast(next.includes(job.id) ? 'Saved on this device' : 'Removed from saved');
  };

  const absoluteShare = () => {
    if (shareUrl.startsWith('http')) return shareUrl;
    if (typeof window === 'undefined') return shareUrl;
    return `${window.location.origin}${shareUrl.startsWith('/') ? '' : '/'}${shareUrl}`;
  };

  const share = async () => {
    const url = absoluteShare();
    try {
      if (navigator.share) {
        await navigator.share({ title: job.title, text: `${job.title} at ${orgLabel}`, url });
        return;
      }
      await navigator.clipboard.writeText(url);
      toast('Link copied');
    } catch {
      /* share sheet dismissed */
    }
  };

  const calendar = () => {
    if (!job.deadline) return;
    const blob = new Blob([icsFor(job, orgLabel, applyHref)], { type: 'text/calendar;charset=utf-8' });
    const href = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = href;
    a.download = `deadline-${job.id.slice(0, 8)}.ics`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(href), 60_000);
    toast('Calendar file downloaded');
  };

  const mailto = `mailto:?subject=${encodeURIComponent(`${job.title} – ${orgLabel}`)}&body=${encodeURIComponent(
    `${job.title}\n${orgLabel}${job.placeLabel ? `, ${job.placeLabel}` : ''}\n${
      job.deadline
        ? `Deadline: ${formatDate(job.deadline)}\n`
        : job.rolling
          ? 'Deadline: Rolling / open until filled\n'
          : ''
    }${applyHref ? `Apply: ${applyHref}\n` : ''}${absoluteShare()}\n`,
  )}`;

  const icons = (
    <div className="flex flex-wrap items-center gap-2">
      <Tip label={saved ? 'Saved on this device. Remove' : 'Save on this device'}>
        <button
          type="button"
          className="aj-icon-btn"
          data-active={saved}
          onClick={toggleSave}
          aria-label={saved ? 'Remove from saved' : 'Save job'}
          aria-pressed={saved}
        >
          <Bookmark size={15} strokeWidth={1.8} fill={saved ? 'currentColor' : 'none'} />
        </button>
      </Tip>
      {job.deadline && (
        <Tip label="Add the deadline to my calendar, reminder 2 days before">
          <button type="button" className="aj-icon-btn" onClick={calendar} aria-label="Add deadline to calendar">
            <CalendarPlus size={15} strokeWidth={1.8} />
          </button>
        </Tip>
      )}
      <Tip label="Share: WhatsApp, LinkedIn, email, or copy link">
        <button type="button" className="aj-icon-btn" onClick={share} aria-label="Share job">
          <Share2 size={15} strokeWidth={1.8} />
        </button>
      </Tip>
      <Tip label="Email this job to myself">
        <a className="aj-icon-btn" href={mailto} aria-label="Email this job">
          <Mail size={15} strokeWidth={1.8} />
        </a>
      </Tip>
    </div>
  );

  return (
    <div className="flex flex-col gap-2">
      {!closed && applyHref && (
        <a
          className="aj-ink-btn inline-flex w-fit items-center gap-2 no-underline"
          href={applyHref}
          target="_blank"
          rel="noopener noreferrer"
        >
          Apply on {orgLabel}
          <ExternalLink size={13} strokeWidth={2} aria-hidden />
        </a>
      )}
      {icons}
      {localToast && (
        <p className="aj-muted m-0" style={{ fontSize: 11 }} role="status">
          {localToast}
        </p>
      )}
    </div>
  );
}
