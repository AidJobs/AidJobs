/**
 * Horizontal star + “aidjobs.co” lockup (same art as `/brand/aidjobs-lockup.png`).
 * Pass `width` for the surface (e.g. admin login ~260). SVG scales crisp at any size.
 * Keep Lucide `AidJobsLogo` in the side menu / small chrome.
 */
const LOCKUP_ASPECT = 192 / 48;

export default function BrandLockup({
  className = '',
  width = 260,
}: {
  className?: string;
  width?: number;
}) {
  const height = Math.round(width / LOCKUP_ASPECT);
  return (
    // eslint-disable-next-line @next/next/no-img-element -- static brand asset; paths embedded in SVG
    <img
      src="/brand/aidjobs-lockup.svg"
      alt="aidjobs.co"
      width={width}
      height={height}
      className={className}
      decoding="async"
    />
  );
}
