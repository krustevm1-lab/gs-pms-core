import { Building2, ChevronRight, Save } from "lucide-react";
import { useEffect, useState } from "react";
import { getApartments, updateApartment } from "../api";
import { SkeletonBlock } from "../Skeleton";
import { useToast } from "../toast";
import type { Apartment } from "../types";

type Draft = { description: string; nightly_price: string; currency: string; owner_name: string };

export default function Apartments() {
  const showToast = useToast();
  const [apartments, setApartments] = useState<Apartment[] | null>(null);
  const [error, setError] = useState("");
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const [saving, setSaving] = useState<string | null>(null);

  function refresh() {
    getApartments()
      .then(setApartments)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load apartments."));
  }

  useEffect(refresh, []);

  function toggleExpanded(apartment: Apartment) {
    if (expandedId === apartment.id) {
      setExpandedId(null);
      return;
    }
    setExpandedId(apartment.id);
    setDrafts((prev) => ({
      ...prev,
      [apartment.id]: prev[apartment.id] ?? {
        description: apartment.description ?? "",
        nightly_price: apartment.nightly_price ?? "",
        currency: apartment.currency ?? "EUR",
        owner_name: apartment.owner?.name ?? "",
      },
    }));
  }

  function updateDraft(id: string, patch: Partial<Draft>) {
    setDrafts((prev) => ({ ...prev, [id]: { ...prev[id], ...patch } as Draft }));
  }

  async function save(apartment: Apartment) {
    const draft = drafts[apartment.id];
    if (!draft) return;
    setSaving(apartment.id);
    try {
      await updateApartment(apartment.id, {
        description: draft.description || null,
        nightly_price: draft.nightly_price ? Number(draft.nightly_price) : null,
        currency: draft.currency || null,
        owner_name: draft.owner_name || null,
      });
      refresh();
      showToast(`Saved ${apartment.code}'s listing details.`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Could not save.", "error");
    } finally {
      setSaving(null);
    }
  }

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

          {list.map((apartment) => {
            const isExpanded = expandedId === apartment.id;
            const draft = drafts[apartment.id];
            return (
              <div key={apartment.id} className="listing-row">
                <button
                  className="apartment-group-toggle"
                  onClick={() => toggleExpanded(apartment)}
                  aria-expanded={isExpanded}
                >
                  <span className={`apartment-group-chevron${isExpanded ? " expanded" : ""}`}>
                    <ChevronRight size={16} />
                  </span>
                  <strong>{apartment.code}</strong>
                  {apartment.owner && <span className="subtitle">{apartment.owner.name}</span>}
                  {apartment.nightly_price && (
                    <span className="subtitle">
                      {apartment.nightly_price} {apartment.currency}/night
                    </span>
                  )}
                </button>

                {isExpanded && draft && (
                  <div className="form-grid">
                    <label>
                      Owner
                      <input
                        type="text"
                        value={draft.owner_name}
                        onChange={(e) => updateDraft(apartment.id, { owner_name: e.target.value })}
                        placeholder="Not set"
                      />
                    </label>
                    <label>
                      Description (shown on the public booking page)
                      <textarea
                        value={draft.description}
                        onChange={(e) => updateDraft(apartment.id, { description: e.target.value })}
                        rows={3}
                      />
                    </label>
                    <label>
                      Nightly price
                      <input
                        type="number"
                        step="0.01"
                        value={draft.nightly_price}
                        onChange={(e) => updateDraft(apartment.id, { nightly_price: e.target.value })}
                      />
                    </label>
                    <label>
                      Currency
                      <select
                        value={draft.currency}
                        onChange={(e) => updateDraft(apartment.id, { currency: e.target.value })}
                      >
                        <option value="EUR">EUR</option>
                        <option value="BGN">BGN</option>
                      </select>
                    </label>
                    <button className="secondary" disabled={saving === apartment.id} onClick={() => save(apartment)}>
                      <Save size={15} />
                      {saving === apartment.id ? "Saving…" : "Save"}
                    </button>
                  </div>
                )}
              </div>
            );
          })}
        </section>
      ))}
    </div>
  );
}
