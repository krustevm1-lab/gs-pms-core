export function SkeletonBlock({
  width = "100%",
  height = 14,
  radius,
}: {
  width?: string | number;
  height?: number;
  radius?: number;
}) {
  return (
    <div
      className="skeleton"
      style={{ width, height, borderRadius: radius ?? Math.min(6, height / 2) }}
    />
  );
}

export function SkeletonStatGrid({ count = 5 }: { count?: number }) {
  return (
    <div className="stat-grid">
      {Array.from({ length: count }).map((_, i) => (
        <div className="stat-card" key={i}>
          <SkeletonBlock width="60%" height={11} />
          <SkeletonBlock width="40%" height={26} />
        </div>
      ))}
    </div>
  );
}

export function SkeletonRows({ count = 4 }: { count?: number }) {
  return (
    <div className="skeleton-rows">
      {Array.from({ length: count }).map((_, i) => (
        <SkeletonBlock key={i} height={16} width={`${85 - i * 8}%`} />
      ))}
    </div>
  );
}
