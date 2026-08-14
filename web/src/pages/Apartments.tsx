import { useEffect, useState } from "react";
import { getApartments } from "../api";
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
  if (!apartments) return <p>Loading…</p>;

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
              <h2>{orgName}</h2>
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
