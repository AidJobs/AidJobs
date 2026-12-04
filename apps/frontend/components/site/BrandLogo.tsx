/** AidJobs brand mark (traced SVG under /brand). Decorative when nested in a labelled link. */
export default function BrandLogo({
  size = 32,
  className = '',
  /** Painted size as a fraction of `size` (layout box stays `size`; use with transform-origin). */
  scale = 1,
  /** Keep in sync with the menu/aside width transition (public 160ms, admin 300ms). */
  scaleDurationMs = 160,
}: {
  size?: number;
  className?: string;
  scale?: number;
  scaleDurationMs?: number;
}) {
  return (
    // eslint-disable-next-line @next/next/no-img-element -- static brand asset; avoid Image optimiser on SVG mark
    <img
      src="/brand/aidjobs-logo.svg"
      alt=""
      width={size}
      height={size}
      className={className}
      decoding="async"
      draggable={false}
      style={{
        display: 'block',
        width: size,
        height: size,
        transform: `scale(${scale})`,
        transformOrigin: 'left center',
        transition: `transform ${scaleDurationMs}ms ease`,
      }}
    />
  );
}
