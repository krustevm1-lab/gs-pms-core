import avatarAdmin from "./assets/avatar-admin.png";
import avatarManager from "./assets/avatar-manager.png";

// Real photos, keyed by username - same pattern as the app logo (a static
// asset swapped in, no upload feature). Falls back to an initial on a
// colored circle for any account without one.
const AVATAR_IMAGES: Record<string, string> = {
  admin: avatarAdmin,
  manager: avatarManager,
};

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
