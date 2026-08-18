import { ChevronRight, Copy, Loader2, Plus, RefreshCw, Save } from "lucide-react";
import { useEffect, useState } from "react";
import {
  ApiError,
  calendarExportUrl,
  createChannelListing,
  getApartments,
  getChannelListings,
  getSharedGroups,
  syncChannelListing,
  syncSharedGroup,
  updateChannelListing,
  updateSharedGroup,
} from "../api";
import { EmptyState } from "../EmptyState";
import { SkeletonRows } from "../Skeleton";
import { useToast } from "../toast";
import type { Apartment, Channel, ChannelListing, FeedSyncResult, SharedInventoryGroup } from "../types";

const CHANNELS: Channel[] = ["BOOKING", "AIRBNB"];

function SyncResultSummary({ result }: { result: FeedSyncResult }) {
  return (
    <div className="sync-result">
      {result.events_seen} events — {result.created} created, {result.updated} updated,{" "}
      {result.cancelled} cancelled, {result.unchanged} unchanged
      {result.removed_from_queue ? `, ${result.removed_from_queue} dropped from queue` : ""}
      {result.skipped.length > 0 && (
        <ul className="sync-result-list">
          {result.skipped.map((s, i) => (
            <li key={i}>{s}</li>
          ))}
        </ul>
      )}
      {result.warnings.length > 0 && (
        <div className="error">
          {result.warnings.map((w, i) => (
            <p key={i} className="no-margin">
              {w}
            </p>
          ))}
        </div>
      )}
    </div>
  );
}

export default function CalendarFeeds() {
  const showToast = useToast();
  const [apartments, setApartments] = useState<Apartment[]>([]);
  const [listings, setListings] = useState<ChannelListing[] | null>(null);
  const [groups, setGroups] = useState<SharedInventoryGroup[]>([]);
  const [feedUrlDrafts, setFeedUrlDrafts] = useState<Record<string, string>>({});
  const [syncResults, setSyncResults] = useState<Record<string, FeedSyncResult>>({});
  const [syncErrors, setSyncErrors] = useState<Record<string, string>>({});
  const [syncingId, setSyncingId] = useState<string | null>(null);
  const [expandedApartments, setExpandedApartments] = useState<Record<string, boolean>>({});
  const [newListing, setNewListing] = useState({ apartment_id: "", channel: "BOOKING" as Channel, feed_url: "" });
  const [formError, setFormError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  function refresh() {
    getChannelListings().then(setListings);
    getSharedGroups().then(setGroups);
  }

  useEffect(() => {
    getApartments().then((list) => {
      setApartments(list);
      setNewListing((f) => ({ ...f, apartment_id: f.apartment_id || list[0]?.id || "" }));
    });
    refresh();
  }, []);

  function draftFor(id: string, current: string | null): string {
    return feedUrlDrafts[id] ?? current ?? "";
  }

  function toggleExpanded(apartmentId: string) {
    setExpandedApartments((prev) => ({ ...prev, [apartmentId]: !prev[apartmentId] }));
  }

  async function saveListingUrl(listing: ChannelListing) {
    await updateChannelListing(listing.id, { feed_url: draftFor(listing.id, listing.feed_url) });
    refresh();
    showToast(`Feed URL saved for ${listing.apartment_code} ${listing.channel}.`);
  }

  async function copyExportLink(listing: ChannelListing) {
    const url = calendarExportUrl(listing.id, listing.export_token);
    try {
      await navigator.clipboard.writeText(url);
      showToast(`Export link for ${listing.apartment_code} ${listing.channel} copied.`);
    } catch {
      showToast(url, "error");
    }
  }

  async function toggleListingActive(listing: ChannelListing) {
    await updateChannelListing(listing.id, { active: !listing.active });
    refresh();
    showToast(`${listing.apartment_code} ${listing.channel} ${listing.active ? "deactivated" : "activated"}.`);
  }

  async function runListingSync(listing: ChannelListing) {
    setSyncErrors((prev) => ({ ...prev, [listing.id]: "" }));
    setSyncingId(listing.id);
    try {
      const result = await syncChannelListing(listing.id);
      setSyncResults((prev) => ({ ...prev, [listing.id]: result }));
      refresh();
    } catch (err) {
      setSyncErrors((prev) => ({
        ...prev,
        [listing.id]: err instanceof ApiError && typeof err.detail === "string" ? err.detail : "Sync failed.",
      }));
    } finally {
      setSyncingId(null);
    }
  }

  async function saveGroupUrl(group: SharedInventoryGroup) {
    await updateSharedGroup(group.id, { feed_url: draftFor(group.id, group.feed_url) });
    refresh();
    showToast(`Feed URL saved for ${group.code}.`);
  }

  async function toggleGroupActive(group: SharedInventoryGroup) {
    await updateSharedGroup(group.id, { active: !group.active });
    refresh();
    showToast(`${group.code} ${group.active ? "deactivated" : "activated"}.`);
  }

  async function runGroupSync(group: SharedInventoryGroup) {
    setSyncErrors((prev) => ({ ...prev, [group.id]: "" }));
    setSyncingId(group.id);
    try {
      const result = await syncSharedGroup(group.id);
      setSyncResults((prev) => ({ ...prev, [group.id]: result }));
      refresh();
    } catch (err) {
      setSyncErrors((prev) => ({
        ...prev,
        [group.id]: err instanceof ApiError && typeof err.detail === "string" ? err.detail : "Sync failed.",
      }));
    } finally {
      setSyncingId(null);
    }
  }

  async function handleAddListing(event: React.FormEvent) {
    event.preventDefault();
    setFormError("");
    setSubmitting(true);
    try {
      await createChannelListing({
        apartment_id: newListing.apartment_id,
        channel: newListing.channel,
        feed_url: newListing.feed_url || null,
      });
      setNewListing((f) => ({ ...f, feed_url: "" }));
      refresh();
      showToast("Channel listing added.");
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Could not add channel listing.");
    } finally {
      setSubmitting(false);
    }
  }

  const listingsByApartment = apartments
    .map((apartment) => ({
      apartment,
      listings: (listings ?? []).filter((l) => l.apartment_id === apartment.id),
    }))
    .filter((group) => group.listings.length > 0);

  return (
    <div>
      <h1>Calendar feeds</h1>
      <p className="subtitle">
        Configure iCal feed URLs here instead of editing a spreadsheet or script. "Sync now" fetches
        the feed immediately; nothing here runs on a schedule yet.
      </p>

      <section className="card">
        <p className="eyebrow">Add</p>
        <h2>New channel listing</h2>
        <form className="form-grid" onSubmit={handleAddListing}>
          <label>
            Apartment
            <select
              value={newListing.apartment_id}
              onChange={(e) => setNewListing((f) => ({ ...f, apartment_id: e.target.value }))}
            >
              {apartments.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.code}
                </option>
              ))}
            </select>
          </label>
          <label>
            Channel
            <select
              value={newListing.channel}
              onChange={(e) => setNewListing((f) => ({ ...f, channel: e.target.value as Channel }))}
            >
              {CHANNELS.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </label>
          <label>
            Feed URL (optional)
            <input
              type="text"
              value={newListing.feed_url}
              onChange={(e) => setNewListing((f) => ({ ...f, feed_url: e.target.value }))}
              placeholder="https://…ics"
            />
          </label>
          <button className="primary" type="submit" disabled={submitting}>
            <Plus size={16} />
            {submitting ? "Adding…" : "Add listing"}
          </button>
        </form>
        {formError && <p className="error">{formError}</p>}
      </section>

      <section className="card">
        <p className="eyebrow">Per apartment</p>
        <h2>Channel listings</h2>

        {!listings ? (
          <SkeletonRows />
        ) : listingsByApartment.length === 0 ? (
          <EmptyState title="No channel listings configured yet" />
        ) : (
          listingsByApartment.map(({ apartment, listings: apartmentListings }) => {
            const isExpanded = !!expandedApartments[apartment.id];
            return (
              <div key={apartment.id} className="listing-row">
                <button
                  className="apartment-group-toggle"
                  onClick={() => toggleExpanded(apartment.id)}
                  aria-expanded={isExpanded}
                >
                  <span className={`apartment-group-chevron${isExpanded ? " expanded" : ""}`}>
                    <ChevronRight size={16} />
                  </span>
                  <strong>{apartment.code}</strong>
                  <span className="apartment-group-badges">
                    {apartmentListings.map((l) => (
                      <span
                        key={l.id}
                        className={`channel-badge channel-badge-${l.channel}${l.active ? "" : " channel-badge-inactive"}`}
                      >
                        {l.channel}
                      </span>
                    ))}
                  </span>
                </button>

                {isExpanded && (
                  <div className="apartment-group-body">
                    {apartmentListings.map((listing) => (
                      <div key={listing.id} className="channel-listing-row">
                        <div className="row-between">
                          <div>
                            <span className={`channel-badge channel-badge-${listing.channel}`}>
                              {listing.channel}
                            </span>{" "}
                            <span className={`pill ${listing.active ? "pill-active" : "pill-cancelled"}`}>
                              {listing.active ? "ACTIVE" : "INACTIVE"}
                            </span>
                          </div>
                          <div style={{ display: "flex", gap: 12 }}>
                            <button className="link-button" onClick={() => copyExportLink(listing)}>
                              <Copy size={13} />
                              Copy export link
                            </button>
                            <button className="link-button" onClick={() => toggleListingActive(listing)}>
                              {listing.active ? "Deactivate" : "Activate"}
                            </button>
                          </div>
                        </div>

                        <p className="subtitle">
                          Paste the export link into {listing.channel === "BOOKING" ? "Booking.com" : "Airbnb"}'s
                          calendar sync settings so a Direct or other-channel booking here blocks it there too.
                        </p>

                        <div className="form-grid">
                          <label>
                            Feed URL
                            <input
                              type="text"
                              value={draftFor(listing.id, listing.feed_url)}
                              onChange={(e) =>
                                setFeedUrlDrafts((prev) => ({ ...prev, [listing.id]: e.target.value }))
                              }
                            />
                          </label>
                          <button className="secondary" onClick={() => saveListingUrl(listing)}>
                            <Save size={15} />
                            Save URL
                          </button>
                          <button
                            className="primary"
                            disabled={!listing.feed_url || syncingId === listing.id}
                            onClick={() => runListingSync(listing)}
                          >
                            {syncingId === listing.id ? (
                              <Loader2 size={16} className="spin" />
                            ) : (
                              <RefreshCw size={16} />
                            )}
                            {syncingId === listing.id ? "Syncing…" : "Sync now"}
                          </button>
                        </div>

                        {syncErrors[listing.id] && <p className="error">{syncErrors[listing.id]}</p>}
                        {syncResults[listing.id] && <SyncResultSummary result={syncResults[listing.id]} />}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            );
          })
        )}
      </section>

      <section className="card">
        <p className="eyebrow">Shared inventory</p>
        <h2>Shared groups</h2>

        {groups.map((group) => (
          <div key={group.id} className="listing-row">
            <div className="row-between">
              <div>
                <strong>{group.code}</strong>{" "}
                <span className="subtitle">({group.apartment_codes.join(" / ")})</span>{" "}
                <span className={`pill ${group.active ? "pill-active" : "pill-cancelled"}`}>
                  {group.active ? "ACTIVE" : "INACTIVE"}
                </span>
              </div>
              <button className="link-button" onClick={() => toggleGroupActive(group)}>
                {group.active ? "Deactivate" : "Activate"}
              </button>
            </div>

            <div className="form-grid">
              <label>
                Feed URL
                <input
                  type="text"
                  value={draftFor(group.id, group.feed_url)}
                  onChange={(e) => setFeedUrlDrafts((prev) => ({ ...prev, [group.id]: e.target.value }))}
                />
              </label>
              <button className="secondary" onClick={() => saveGroupUrl(group)}>
                <Save size={15} />
                Save URL
              </button>
              <button
                className="primary"
                disabled={!group.feed_url || syncingId === group.id}
                onClick={() => runGroupSync(group)}
              >
                {syncingId === group.id ? <Loader2 size={16} className="spin" /> : <RefreshCw size={16} />}
                {syncingId === group.id ? "Syncing…" : "Sync now"}
              </button>
            </div>

            {syncErrors[group.id] && <p className="error">{syncErrors[group.id]}</p>}
            {syncResults[group.id] && <SyncResultSummary result={syncResults[group.id]} />}
          </div>
        ))}
      </section>
    </div>
  );
}
