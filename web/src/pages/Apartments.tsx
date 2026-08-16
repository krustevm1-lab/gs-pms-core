import { Building2 } from "lucide-react";
import { useEffect, useState } from "react";
import { getApartments } from "../api";
import { SkeletonBlock } from "../Skeleton";
import type { Apartment } from "../types";

export default function Apartments() {
  const [apartments, setApartments] = useState<Apartment[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    getApartments()
      .then(setApartments)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load apartments."));
  }, []);

  if (error) return <p className="error">{error}</p>;
  if (!apartments) {
    return (
      <div>
        <h1>Apartments</h1>
        <SkeletonBlock width={220} height={13} />
        {[0, 1].map((i) => (
          <section className="card" key={i}>
            <SkeletonBlock width={140} height={16} />
            <div className="chip-row" style={{ marginTop: 12 }}>
              {Array.from({ length: 6 }).map((_, j) => (
                <SkeletonBlock key={j} width={48} height={26} radius={8} />
              ))}
            </div>
          </section>
        ))}
      </div>
    );
  }

  const byOrg = new Map<string, Apartment[]>();
  for (const apartment of apartments) {
    const key = apartment.organization.name;
    const list = byOrg.get(key) ?? [];
    list.push(apartment);
    byOrg.set(key, list);
  }

  return (
    <div>
      <h1>Apartments</h1>
      <p className="subtitle">{apartments.length} apartments across {byOrg.size} organizations</p>

      {[...byOrg.entries()].map(([orgName, list]) => (
        <section key={orgName} className="card">
          <div className="row-between">
            <div>
              <p className="eyebrow">Organization</p>
              <h2>
                <Building2 size={16} className="heading-icon" />
                {orgName}
              </h2>
            </div>
            <span className="pill">{list[0].organization.ownership_model}</span>
          </div>
          <p className="subtitle">{list.length} apartments</p>
          <div className="chip-row">
            {list.map((apartment) => (
              <span className="chip" key={apartment.id}>
                {apartment.code}
              </span>
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}
