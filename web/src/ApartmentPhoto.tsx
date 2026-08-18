import { Building2 } from "lucide-react";
import { APARTMENT_PHOTOS } from "./apartmentPhotos";

export function ApartmentPhoto({ code }: { code: string }) {
  const src = APARTMENT_PHOTOS[code];

  if (src) {
    return <img src={src} alt={code} className="apartment-photo" />;
  }

  return (
    <div className="apartment-photo apartment-photo-fallback">
      <Building2 size={22} />
    </div>
  );
}
