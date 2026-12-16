import { CalendarDays, Clock, MapPin } from 'lucide-react';
import type { ReactNode } from 'react';

/**
 * Title block shared by panel density and the job leaf.
 * Callers pass place/deadline rows already composed (icons + text).
 */
export default function JobIdentity({
  org,
  title,
  leading,
  placeRow,
  deadlineRow,
  extraMeta,
  trailing,
  as: TitleTag = 'h2',
}: {
  org: string;
  title: string;
  /** e.g. OrgMark */
  leading?: ReactNode;
  placeRow?: ReactNode;
  deadlineRow?: ReactNode;
  /** Freshness etc. */
  extraMeta?: ReactNode;
  /** e.g. panel Close button */
  trailing?: ReactNode;
  as?: 'h1' | 'h2';
}) {
  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center gap-2">
        {leading}
        <span className="aj-muted min-w-0 flex-1 truncate">{org}</span>
        {trailing}
      </div>
      <TitleTag style={{ fontSize: 15, fontWeight: 650, lineHeight: 1.35, margin: 0 }}>{title}</TitleTag>
      {(placeRow || deadlineRow || extraMeta) && (
        <div className="flex flex-col gap-2">
          {placeRow}
          {deadlineRow}
          {extraMeta}
        </div>
      )}
    </div>
  );
}

export function JobMetaRow({
  icon,
  children,
}: {
  icon: 'place' | 'deadline' | 'posted';
  children: ReactNode;
}) {
  const Icon = icon === 'place' ? MapPin : icon === 'posted' ? CalendarDays : Clock;
  return (
    <div className="flex items-center gap-2">
      <Icon size={14} strokeWidth={1.8} className="aj-faint shrink-0" aria-hidden />
      {children}
    </div>
  );
}
