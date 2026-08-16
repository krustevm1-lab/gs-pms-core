// Real photos get dropped in here per-username, same pattern as the app
// logo (a static asset swapped in, no upload feature) - falls back to an
// initial on a colored circle until then.
const AVATAR_IMAGES: Record<string, string> = {};

export function Avatar({
  username,
  displayName,
  size = 32,
}: {
  username: string;
  displayName: string;
  size?: number;
}) {
  const src = AVATAR_IMAGES[username];

  if (src) {
    return (
      <img
        src={src}
        alt={displayName}
        className="avatar"
        style={{ width: size, height: size }}
      />
    );
  }

  return (
    <span
      className="avatar avatar-fallback"
      style={{ width: size, height: size, fontSize: size * 0.42 }}
    >
      {displayName.charAt(0).toUpperCase()}
    </span>
  );
}
