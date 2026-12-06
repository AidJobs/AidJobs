'use client';

import {
  Briefcase,
  FileSignature,
  House,
  Hourglass,
  Languages,
  Layers,
  ShieldCheck,
  Target,
  Users,
} from 'lucide-react';
import {
  contractChipHint,
  gradeHint,
  LEVEL_HINT,
  sectorProvenanceHint,
  typicalExperience,
  type Facts,
} from '@/lib/site/facts';
import { WORK_STYLE_REMOTE_LABEL } from '@/lib/site/jobs';
import FactChip from './FactChip';

/** Fact chips shared by the home panel and the job leaf. */
export default function JobFactChips({
  facts,
  title,
  modalityLabel,
  showCountryRemoteHint = false,
}: {
  facts: Facts;
  /** Job title — used for Contract title-vs-listing tip (Package E). */
  title?: string;
  /** Remote / Home-based / Hybrid label when applicable. */
  modalityLabel?: string | null;
  /** When true, remote tip mentions duty-station country also listed. */
  showCountryRemoteHint?: boolean;
}) {
  const f = facts;
  const sectorChips =
    f.sector_primary.length > 0
      ? f.sector_primary.map((row) => ({
          key: row.id,
          label: row.browse || row.label,
          provenance: row.provenance,
        }))
      : f.sectors.map((s) => ({
          key: s,
          label: s,
          provenance: f.sector_provenance,
        }));
  const sdgChips = f.sdg_primary.length > 0 ? f.sdg_primary : f.sdgs;
  const hasFacts =
    sectorChips.length > 0 ||
    sdgChips.length > 0 ||
    f.roles.length > 0 ||
    f.contract ||
    f.level ||
    f.grade ||
    f.duration ||
    f.openTo ||
    Boolean(modalityLabel) ||
    Boolean(f.language && f.language !== 'English');

  if (!hasFacts) return null;

  return (
    <div className="flex flex-wrap gap-1.5">
      {sectorChips.map((s) => (
        <FactChip
          key={s.key}
          icon={<Target size={12} />}
          label={s.label}
          hint={sectorProvenanceHint(s.provenance)}
        />
      ))}
      {sdgChips.map((s) => {
        const prov =
          f.sdg_primary.find((x) => x.goal === s.goal)?.provenance ?? f.sector_provenance;
        return (
          <FactChip
            key={`sdg-${s.goal}`}
            icon={<span className="aj-sdg-dot" style={{ background: s.colour }} aria-hidden />}
            label={`SDG ${s.goal}`}
            hint={`SDG ${s.goal}: ${s.name}. ${sectorProvenanceHint(prov)}`}
          />
        );
      })}
      {f.roles.map((role) => (
        <FactChip key={role} icon={<Briefcase size={12} />} label={role} hint={`Function: ${role}`} />
      ))}
      {f.contract && (
        <FactChip
          icon={<FileSignature size={12} />}
          label={f.contract}
          hint={contractChipHint(title ?? '', f.contract)}
        />
      )}
      {f.level && (
        <FactChip icon={<Layers size={12} />} label={f.level} hint={`Level: ${LEVEL_HINT[f.level]}`} />
      )}
      {f.grade && (
        <FactChip
          icon={<ShieldCheck size={12} />}
          label={typicalExperience(f.grade) ? `${f.grade} · ${typicalExperience(f.grade)}` : f.grade}
          hint={gradeHint(f.grade)}
        />
      )}
      {f.duration && (
        <FactChip icon={<Hourglass size={12} />} label={f.duration} hint="Contract length, read from the title" />
      )}
      {f.openTo && (
        <FactChip
          icon={<Users size={12} />}
          label={f.openTo === 'Nationals' ? 'Nationals' : 'International'}
          hint={
            f.openTo === 'Nationals'
              ? 'Open to nationals of the duty-station country'
              : 'Open to international candidates'
          }
        />
      )}
      {modalityLabel ? (
        <FactChip
          icon={<House size={12} />}
          label={modalityLabel}
          hint={
            showCountryRemoteHint
              ? `${WORK_STYLE_REMOTE_LABEL} (duty-station country also listed)`
              : WORK_STYLE_REMOTE_LABEL
          }
        />
      ) : null}
      {f.language && f.language !== 'English' && (
        <FactChip
          icon={<Languages size={12} />}
          label={f.language}
          hint={`Advert written in ${f.language}`}
        />
      )}
    </div>
  );
}
