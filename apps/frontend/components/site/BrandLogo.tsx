/** AidJobs brand mark (traced SVG under /brand). Decorative when nested in a labelled link. */
export default function BrandLogo({
  size = 32,
  className = '',
  /** Match the parent rail width transition so the mark does not jump ahead of the rail. */
  animateSize = false,
  /** Keep in sync with the menu/aside width transition (public 160ms, admin 300ms). */
  sizeDurationMs = 160,
}: {
  size?: number;
  className?: string;
  animateSize?: boolean;
  sizeDurationMs?: number;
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
        maxWidth: '100%',
        ...(animateSize
          ? {
              transition: `width ${sizeDurationMs}ms ease, height ${sizeDurationMs}ms ease`,
              willChange: 'width, height',
            }
          : null),
      }}
    />
  );
}
