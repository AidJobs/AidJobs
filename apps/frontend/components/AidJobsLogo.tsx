import BrandLogo from '@/components/site/BrandLogo';

interface AidJobsLogoProps {
  className?: string;
  size?: 'sm' | 'md' | 'lg';
}

const PX = { sm: 64, md: 96, lg: 128 } as const;

/** Full brand mark for legacy call sites; prefer BrandLogo in new UI. */
export default function AidJobsLogo({ className = '', size = 'md' }: AidJobsLogoProps) {
  return (
    <div className={`${className} mx-auto flex items-center justify-center`}>
      <BrandLogo size={PX[size]} />
    </div>
  );
}
