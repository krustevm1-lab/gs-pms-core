import { CalendarDays, MessageCircleHeart, Search, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { ApiError, getAvailability, submitBookingRequest } from "../api";
import { ApartmentPhoto } from "../ApartmentPhoto";
import { BrandBackdrop } from "../Backdrop";
import logo from "../assets/logo.png";
import mascotCaptain from "../assets/mascot-captain.png";
import { EmptyState } from "../EmptyState";
import { SkeletonRows } from "../Skeleton";
import type { Apartment } from "../types";

type Step = "search" | "results" | "form" | "done";

export default function Booking() {
  const [step, setStep] = useState<Step>("search");
  const [checkIn, setCheckIn] = useState("");
  const [checkOut, setCheckOut] = useState("");
  const [apartments, setApartments] = useState<Apartment[] | null>(null);
  const [searchError, setSearchError] = useState("");
  const [searching, setSearching] = useState(false);

  const [selected, setSelected] = useState<Apartment | null>(null);
  const [guestName, setGuestName] = useState("");
  const [guestPhone, setGuestPhone] = useState("");
  const [guestEmail, setGuestEmail] = useState("");
  const [notes, setNotes] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState("");

  async function handleSearch(event: React.FormEvent) {
    event.preventDefault();
    setSearchError("");
    setSearching(true);
    try {
      const results = await getAvailability(checkIn, checkOut);
      setApartments(results);
      setStep("results");
    } catch (err) {
      setSearchError(
        err instanceof ApiError && typeof err.detail === "string"
          ? err.detail
          : "Could not search availability.",
      );
    } finally {
      setSearching(false);
    }
  }

  function pickApartment(apartment: Apartment) {
    setSelected(apartment);
    setSubmitError("");
    setStep("form");
  }

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    if (!selected) return;
    setSubmitError("");
    setSubmitting(true);
    try {
      await submitBookingRequest({
        apartment_id: selected.id,
        check_in: checkIn,
        check_out: checkOut,
        guest_name: guestName,
        guest_phone: guestPhone || null,
        guest_email: guestEmail || null,
        notes: notes || null,
      });
      setStep("done");
    } catch (err) {
      setSubmitError(
        err instanceof ApiError && typeof err.detail === "string"
          ? err.detail
          : "Could not submit your request.",
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div>
      <div className="booking-hero">
        <BrandBackdrop />
        <div className="booking-hero-content">
          <img src={logo} alt="GS Apartments" className="booking-hero-logo" />
          <h1>Book directly with us</h1>
          <p>Pick your dates, choose an apartment, and we'll confirm with you personally.</p>
          <div className="booking-trust-row">
            <span>
              <ShieldCheck size={15} /> No booking fees
            </span>
            <span>
              <MessageCircleHeart size={15} /> Direct confirmation from us
            </span>
          </div>
        </div>
      </div>

      <div className="public-page">
        {step === "search" && (
          <form className="form-grid booking-search-card" onSubmit={handleSearch}>
            <label>
              Check-in
              <input type="date" value={checkIn} onChange={(e) => setCheckIn(e.target.value)} required />
            </label>
            <label>
              Check-out
              <input type="date" value={checkOut} onChange={(e) => setCheckOut(e.target.value)} required />
            </label>
            <button className="primary" type="submit" disabled={searching}>
              <Search size={16} />
              {searching ? "Searching…" : "Search availability"}
            </button>
            {searchError && <p className="error">{searchError}</p>}
          </form>
        )}

        {step === "results" && (
          <div>
            <p className="subtitle">
              <CalendarDays size={14} className="heading-icon" /> {checkIn} → {checkOut}{" "}
              <button className="link-button" onClick={() => setStep("search")}>
                Change dates
              </button>
            </p>

            {!apartments ? (
              <SkeletonRows />
            ) : apartments.length === 0 ? (
              <EmptyState title="Nothing available for these dates" subtitle="Try a different date range." />
            ) : (
              <div className="apartment-card-grid">
                {apartments.map((apartment) => (
                  <div key={apartment.id} className="apartment-card">
                    <ApartmentPhoto code={apartment.code} />
                    <div className="apartment-card-body">
                      <strong>{apartment.code}</strong>
                      {apartment.description && (
                        <p className="apartment-card-description">{apartment.description}</p>
                      )}
                      {apartment.nightly_price && (
                        <p className="apartment-card-price">
                          {apartment.nightly_price} {apartment.currency ?? ""} / night
                        </p>
                      )}
                      <button className="primary" onClick={() => pickApartment(apartment)}>
                        Request to book
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {step === "form" && selected && (
          <form className="form-grid booking-search-card" onSubmit={handleSubmit}>
            <p className="subtitle">
              {selected.code}, {checkIn} → {checkOut}{" "}
              <button type="button" className="link-button" onClick={() => setStep("results")}>
                Choose a different apartment
              </button>
            </p>
            <label>
              Your name
              <input type="text" value={guestName} onChange={(e) => setGuestName(e.target.value)} required />
            </label>
            <label>
              Phone
              <input type="text" value={guestPhone} onChange={(e) => setGuestPhone(e.target.value)} />
            </label>
            <label>
              Email
              <input type="email" value={guestEmail} onChange={(e) => setGuestEmail(e.target.value)} />
            </label>
            <label>
              Anything we should know?
              <textarea value={notes} onChange={(e) => setNotes(e.target.value)} rows={3} />
            </label>
            <button className="primary" type="submit" disabled={submitting}>
              {submitting ? "Sending…" : "Send request"}
            </button>
            {submitError && <p className="error">{submitError}</p>}
          </form>
        )}

        {step === "done" && (
          <div className="booking-done-card">
            <div className="booking-done-bubble">
              <p>Request received! We'll be in touch soon.</p>
            </div>
            <img src={mascotCaptain} alt="" className="booking-done-mascot" aria-hidden="true" />
            <h2>Thanks, {guestName.split(" ")[0]}!</h2>
            <p className="subtitle">
              We've received your request for {selected?.code} and will get back to you shortly to confirm.
            </p>
          </div>
        )}
      </div>
    </div>
  );
}
