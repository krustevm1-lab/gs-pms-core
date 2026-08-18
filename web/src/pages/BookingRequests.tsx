import { Check, X } from "lucide-react";
import { useEffect, useState } from "react";
import { approveBookingRequest, getBookingRequests, rejectBookingRequest } from "../api";
import { EmptyState } from "../EmptyState";
import { SkeletonRows } from "../Skeleton";
import { useToast } from "../toast";
import type { BookingRequest } from "../types";

export default function BookingRequests() {
  const showToast = useToast();
  const [requests, setRequests] = useState<BookingRequest[] | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});

  function refresh() {
    getBookingRequests().then(setRequests);
  }

  useEffect(refresh, []);

  async function approve(request: BookingRequest) {
    setBusyId(request.id);
    setErrors((prev) => ({ ...prev, [request.id]: "" }));
    try {
      await approveBookingRequest(request.id);
      refresh();
      showToast(`Booked ${request.apartment_code} for ${request.guest_name}.`);
    } catch (err) {
      setErrors((prev) => ({
        ...prev,
        [request.id]: err instanceof Error ? err.message : "Could not approve this request.",
      }));
    } finally {
      setBusyId(null);
    }
  }

  async function reject(request: BookingRequest) {
    setBusyId(request.id);
    setErrors((prev) => ({ ...prev, [request.id]: "" }));
    try {
      await rejectBookingRequest(request.id, null);
      refresh();
      showToast(`Declined the request from ${request.guest_name}.`);
    } catch (err) {
      setErrors((prev) => ({
        ...prev,
        [request.id]: err instanceof Error ? err.message : "Could not decline this request.",
      }));
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div>
      <h1>Booking requests</h1>
      <p className="subtitle">
        Guests submitting through the public booking page land here first — nothing goes on the real
        calendar until you approve it. Approving creates a real Direct reservation.
      </p>

      <section className="card">
        {!requests ? (
          <SkeletonRows />
        ) : requests.length === 0 ? (
          <EmptyState title="Nothing pending" subtitle="No guest booking requests waiting on you." />
        ) : (
          requests.map((request) => (
            <div key={request.id} className="listing-row">
              <div className="row-between">
                <div>
                  <strong>{request.apartment_code}</strong>{" "}
                  <span className="subtitle">
                    {request.check_in} → {request.check_out}
                  </span>
                  <p className="subtitle">
                    {request.guest_name}
                    {request.guest_phone && ` · ${request.guest_phone}`}
                    {request.guest_email && ` · ${request.guest_email}`}
                  </p>
                  {request.notes && <p className="subtitle">"{request.notes}"</p>}
                </div>
                <div className="button-row">
                  <button
                    className="primary"
                    disabled={busyId === request.id}
                    onClick={() => approve(request)}
                  >
                    <Check size={15} />
                    Approve
                  </button>
                  <button
                    className="secondary"
                    disabled={busyId === request.id}
                    onClick={() => reject(request)}
                  >
                    <X size={15} />
                    Decline
                  </button>
                </div>
              </div>
              {errors[request.id] && <p className="error">{errors[request.id]}</p>}
            </div>
          ))
        )}
      </section>
    </div>
  );
}
