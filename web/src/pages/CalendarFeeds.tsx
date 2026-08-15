import { useEffect, useState } from "react";
import {
  ApiError,
  createChannelListing,
  getApartments,
  getChannelListings,
  getSharedGroups,
  syncChannelListing,
  syncSharedGroup,
  updateChannelListing,
  updateSharedGroup,
} from "../api";
import type { Apartment, Channel, ChannelListing, FeedSyncResult, SharedInventoryGroup } from "../types";

const CHANNELS: Channel[] = ["BOOKING", "AIRBNB"];

function SyncResultSummary({ result }: { result: FeedSyncResult }) {
  return (
    <div className="subtitle" style={{ marginTop: 8 }}>
      {result.events_seen} events — {result.created} created, {result.updated} updated,{" "}
      {result.cancelled} cancelled, {result.unchanged} unchanged
      {result.removed_from_queue ? `, ${result.removed_from_queue} dropped from queue` : ""}
      {result.skipped.length > 0 && (
        <ul>
          {result.skipped.map((s, i) => (
            <li key={i}>{s}</li>
          ))}
        </ul>
      )}
      {result.warnings.length > 0 && (
        <div className="error">
          {result.warnings.map((w, i) => (
            <p key={i} style={{ margin: 0 }}>
              {w}
            </p>
          ))}
        </div>
      )}
    </div>
  );
}

export default function CalendarFeeds() {
  const [apartments, setApartments] = useState<Apartment[]>([]);
  const [listings, setListings] = useState<ChannelListing[]>([]);
  const [groups, setGroups] = useState<SharedInventoryGroup[]>([]);
  const [feedUrlDrafts, setFeedUrlDrafts] = useState<Record<string, string>>({});
  const [syncResults, setSyncResults] = useState<Record<string, FeedSyncResult>>({});
  const [syncErrors, setSyncErrors] = useState<Record<string, string>>({});
  const [newListing, setNewListing] = useState({ apartment_id: "", channel: "BOOKING" as Channel, feed_url: "" });
  const [formError, setFormError] = useState("");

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

  async function saveListingUrl(listing: ChannelListing) {
    await updateChannelListing(listing.id, { feed_url: draftFor(listing.id, listing.feed_url) });
    refresh();
  }

  async function toggleListingActive(listing: ChannelListing) {
    await updateChannelListing(listing.id, { active: !listing.active });
    refresh();
  }

  async function runListingSync(listing: ChannelListing) {
    setSyncErrors((prev) => ({ ...prev, [listing.id]: "" }));
    try {
      const result = await syncChannelListing(listing.id);
      setSyncResults((prev) => ({ ...prev, [listing.id]: result }));
      refresh();
    } catch (err) {
      setSyncErrors((prev) => ({
        ...prev,
        [listing.id]: err instanceof ApiError && typeof err.detail === "string" ? err.detail : "Sync failed.",
      }));
    }
  }

  async function saveGroupUrl(group: SharedInventoryGroup) {
    await updateSharedGroup(group.id, { feed_url: draftFor(group.id, group.feed_url) });
    refresh();
  }

  async function toggleGroupActive(group: SharedInventoryGroup) {
    await updateSharedGroup(group.id, { active: !group.active });
    refresh();
  }

  async function runGroupSync(group: SharedInventoryGroup) {
    setSyncErrors((prev) => ({ ...prev, [group.id]: "" }));
    try {
      const result = await syncSharedGroup(group.id);
      setSyncResults((prev) => ({ ...prev, [group.id]: result }));
      refresh();
    } catch (err) {
      setSyncErrors((prev) => ({
        ...prev,
        [group.id]: err instanceof ApiError && typeof err.detail === "string" ? err.detail : "Sync failed.",
      }));
    }
  }

  async function handleAddListing(event: React.FormEvent) {
    event.preventDefault();
    setFormError("");
    try {
      await createChannelListing({
        apartment_id: newListing.apartment_id,
        channel: newListing.channel,
        feed_url: newListing.feed_url || null,
      });
      setNewListing((f) => ({ ...f, feed_url: "" }));
      refresh();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Could not add channel listing.");
    }
  }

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
          <button className="primary" type="submit">
            Add listing
          </button>
        </form>
        {formError && <p className="error">{formError}</p>}
      </section>

      <section className="card">
        <p className="eyebrow">Per apartment</p>
        <h2>Channel listings</h2>

        {listings.length === 0 ? (
          <p className="subtitle">No channel listings configured yet.</p>
        ) : (
          listings.map((listing) => (
            <div key={listing.id} className="card" style={{ marginBottom: 12 }}>
              <div className="row-between">
                <div>
                  <strong>{listing.apartment_code}</strong>{" "}
                  <span className={`channel-badge channel-badge-${listing.channel}`}>
                    {listing.channel}
                  </span>{" "}
                  <span className={`pill ${listing.active ? "pill-active" : "pill-cancelled"}`}>
                    {listing.active ? "ACTIVE" : "INACTIVE"}
                  </span>
                </div>
                <button className="link-button" onClick={() => toggleListingActive(listing)}>
                  {listing.active ? "Deactivate" : "Activate"}
                </button>
              </div>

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
                <button className="primary" onClick={() => saveListingUrl(listing)}>
                  Save URL
                </button>
                <button
                  className="primary"
                  disabled={!listing.feed_url}
                  onClick={() => runListingSync(listing)}
                >
                  Sync now
                </button>
              </div>

              {syncErrors[listing.id] && <p className="error">{syncErrors[listing.id]}</p>}
              {syncResults[listing.id] && <SyncResultSummary result={syncResults[listing.id]} />}
            </div>
          ))
        )}
      </section>

      <section className="card">
        <p className="eyebrow">Shared inventory</p>
        <h2>Shared groups</h2>

        {groups.map((group) => (
          <div key={group.id} className="card" style={{ marginBottom: 12 }}>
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
              <button className="primary" onClick={() => saveGroupUrl(group)}>
                Save URL
              </button>
              <button className="primary" disabled={!group.feed_url} onClick={() => runGroupSync(group)}>
                Sync now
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
