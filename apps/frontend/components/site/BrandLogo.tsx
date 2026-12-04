/** AidJobs brand mark (traced SVG under /brand). Decorative when nested in a labelled link. */
export default function BrandLogo({
  size = 32,
  className = '',
}: {
  size?: number;
  className?: string;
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
    />
  );
}
