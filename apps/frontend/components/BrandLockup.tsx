/** Horizontal star + wordmark lockup (`/brand/aidjobs-lockup.svg`). Use on admin login and share surfaces; keep Lucide `AidJobsLogo` in the side menu at small sizes. */
const LOCKUP_ASPECT = 140 / 40;

export default function BrandLockup({
  className = '',
  width = 200,
}: {
  className?: string;
  width?: number;
}) {
  const height = Math.round(width / LOCKUP_ASPECT);
  return (
    // eslint-disable-next-line @next/next/no-img-element -- static brand asset; paths embedded in SVG
    <img
      src="/brand/aidjobs-lockup.svg"
      alt="aidjobs"
      width={width}
      height={height}
      className={className}
      decoding="async"
    />
  );
}