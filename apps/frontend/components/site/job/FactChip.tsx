'use client';

import type { ReactNode } from 'react';
import Tip from '../Tip';

export default function FactChip({
  icon,
  label,
  hint,
}: {
  icon: ReactNode;
  label: string;
  hint: string;
}) {
  return (
    <Tip label={hint}>
      <span className="aj-chip" style={{ height: 26, fontSize: 12 }} tabIndex={0}>
        {icon}
        {label}
      </span>
    </Tip>
  );
}
