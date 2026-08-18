import { Plane, Sun } from "lucide-react";

// Beach umbrella (open canopy on a straight pole, ribs radiating to a
// scalloped edge) - lucide's own "Umbrella" icon is a closed rain umbrella
// with a curved handle, wrong silhouette for this brand. Hand-drawn to
// match the logo's umbrella instead. Shared between Login and the public
// booking page - same brand motif, not two different hand-drawn icons.
export function BeachUmbrellaIcon({ className }: { className?: string }) {
  return (
    <svg
      className={className}
      viewBox="0 0 100 100"
      fill="none"
      stroke="currentColor"
      strokeWidth={1}
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d="M8 42 Q50 8 92 42 Q71 30 50 42 Q29 30 8 42 Z" />
      <path d="M50 42 L50 88" />
      <path d="M50 42 L18 40 M50 42 L34 32 M50 42 L50 26 M50 42 L66 32 M50 42 L82 40" />
      <path d="M50 88 Q56 92 50 96 Q44 92 50 88" />
    </svg>
  );
}

// Decorative backdrop echoing the brand mark's own motif (plane/sun/
// umbrella/horizon) instead of an unrelated stock photo - reuses lucide's
// icons at large scale rather than hand-authored SVG paths, since those
// are already proven to render correctly everywhere else in the app.
export function BrandBackdrop() {
  return (
    <div className="brand-backdrop" aria-hidden="true">
      <Plane className="brand-backdrop-icon brand-backdrop-plane" strokeWidth={1} />
      <Sun className="brand-backdrop-icon brand-backdrop-sun" strokeWidth={1} />
      <BeachUmbrellaIcon className="brand-backdrop-icon brand-backdrop-umbrella" />
      <svg className="brand-backdrop-horizon" viewBox="0 0 1000 200" preserveAspectRatio="none">
        <path d="M0,140 Q500,40 1000,140" />
      </svg>
    </div>
  );
}
