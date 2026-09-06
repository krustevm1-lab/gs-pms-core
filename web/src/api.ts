import type {
  Apartment,
  ApartmentUpdateInput,
  AuditLogEntry,
  BookingRequest,
  BookingRequestSubmitInput,
  ChannelListing,
  ChannelListingCreateInput,
  ChannelListingUpdateInput,
  CleaningTaskItem,
  CleaningTaskType,
  DashboardSummary,
  FeedSyncResult,
  GmailSyncResult,
  Guest,
  GuestUpdateInput,
  LoginEvent,
  OversightSummary,
  OwnerAccount,
  OwnerLedgerGroup,
  OwnerSessionResult,
  Reservation,
  ReservationCreateInput,
  SessionResult,
  SharedInventoryGroup,
  SharedQueueItem,
  SharedResolveResult,
  SyncRun,
  UnmatchedImportItem,
  UserAccount,
} from "./types";

const BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

class ApiError extends Error {
  status: number;
  detail: unknown;

  constructor(status: number, detail: unknown) {
    super(typeof detail === "string" ? detail : JSON.stringify(detail));
    this.status = status;
    this.detail = detail;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE_URL}${path}`, {
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    ...init,
  });

  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new ApiError(response.status, body?.detail ?? body);
  }

  // 204 No Content (e.g. a DELETE) has no body to parse.
  if (response.status === 204) {
    return undefined as T;
  }

  return response.json() as Promise<T>;
}

export function login(username: string, password: string): Promise<SessionResult> {
  return request("/auth/login", { method: "POST", body: JSON.stringify({ username, password }) });
}

export function logout(): Promise<SessionResult> {
  return request("/auth/logout", { method: "POST" });
}

export function getSession(): Promise<SessionResult> {
  return request("/auth/session");
}

export function getApartments(): Promise<Apartment[]> {
  return request("/apartments");
}

export function updateApartment(id: string, input: ApartmentUpdateInput): Promise<Apartment> {
  return request(`/apartments/${id}`, { method: "PATCH", body: JSON.stringify(input) });
}

export function getReservations(options?: {
  apartmentId?: string;
  fromDate?: string;
  toDate?: string;
}): Promise<Reservation[]> {
  const params = new URLSearchParams();
  if (options?.apartmentId) params.set("apartment_id", options.apartmentId);
  if (options?.fromDate) params.set("from_date", options.fromDate);
  if (options?.toDate) params.set("to_date", options.toDate);

  const query = params.toString();
  return request(`/reservations${query ? `?${query}` : ""}`);
}

export function createReservation(input: ReservationCreateInput): Promise<Reservation> {
  return request("/reservations", { method: "POST", body: JSON.stringify(input) });
}

export function cancelReservation(id: string): Promise<Reservation> {
  return request(`/reservations/${id}/cancel`, { method: "POST" });
}

export function reopenReservationForReview(id: string): Promise<Reservation> {
  return request(`/reservations/${id}/reopen-for-review`, { method: "POST" });
}

export function updateReservationGuest(id: string, guestName: string | null): Promise<Reservation> {
  return request(`/reservations/${id}`, {
    method: "PATCH",
    body: JSON.stringify({ guest_name: guestName }),
  });
}

export function updateReservationPayment(
  id: string,
  paid: boolean,
  amountPaid: number | null,
): Promise<Reservation> {
  return request(`/reservations/${id}`, {
    method: "PATCH",
    body: JSON.stringify({ paid, amount_paid: amountPaid }),
  });
}

export function updateReservationBreakfast(id: string, breakfast: number | null): Promise<Reservation> {
  return request(`/reservations/${id}`, {
    method: "PATCH",
    body: JSON.stringify({ breakfast }),
  });
}

export function updateReservationCommission(id: string, commission: number | null): Promise<Reservation> {
  return request(`/reservations/${id}`, {
    method: "PATCH",
    body: JSON.stringify({ commission }),
  });
}

export function getUnmatchedKammItems(): Promise<UnmatchedImportItem[]> {
  return request("/kamm/unmatched");
}

export function resolveUnmatchedKammItem(
  id: string,
  input: {
    apartment_id: string;
    check_in?: string | null;
    check_out?: string | null;
    guest_name?: string | null;
  },
): Promise<UnmatchedImportItem> {
  return request(`/kamm/unmatched/${id}/resolve`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function dismissUnmatchedKammItem(id: string): Promise<UnmatchedImportItem> {
  return request(`/kamm/unmatched/${id}/dismiss`, { method: "POST" });
}

export function syncGmailKammNotifications(): Promise<GmailSyncResult> {
  return request("/gmail/sync-kamm-notifications", { method: "POST" });
}

export function syncGmailAirbnbConfirmations(): Promise<GmailSyncResult> {
  return request("/gmail/sync-airbnb-confirmations", { method: "POST" });
}

export function getDashboardSummary(): Promise<DashboardSummary> {
  return request("/dashboard/summary");
}

export function getAuditLog(): Promise<AuditLogEntry[]> {
  return request("/audit");
}

export function getLoginEvents(): Promise<LoginEvent[]> {
  return request("/login-events");
}

export function getSharedQueue(): Promise<SharedQueueItem[]> {
  return request("/shared-queue");
}

export function getSyncRuns(): Promise<SyncRun[]> {
  return request("/sync-runs");
}

export function getOversightSummary(): Promise<OversightSummary> {
  return request("/oversight/summary");
}

export function getUsers(): Promise<UserAccount[]> {
  return request("/users");
}

export function setUserActive(id: string, active: boolean, actionPassword: string): Promise<UserAccount> {
  return request(`/users/${id}`, {
    method: "PATCH",
    body: JSON.stringify({ active, action_password: actionPassword }),
  });
}

export function setActionPassword(newPassword: string): Promise<UserAccount> {
  return request("/users/me/action-password", {
    method: "POST",
    body: JSON.stringify({ new_password: newPassword }),
  });
}

export function setSecondaryPassword(userId: string, newPassword: string): Promise<UserAccount> {
  return request(`/users/${userId}/secondary-password`, {
    method: "POST",
    body: JSON.stringify({ new_password: newPassword }),
  });
}

export function verifyActionPassword(password: string): Promise<{ verified: boolean }> {
  return request("/users/me/verify-action-password", {
    method: "POST",
    body: JSON.stringify({ password }),
  });
}

export function getGuests(): Promise<Guest[]> {
  return request("/guests");
}

export function updateGuest(id: string, input: GuestUpdateInput): Promise<Guest> {
  return request(`/guests/${id}`, { method: "PATCH", body: JSON.stringify(input) });
}

export function getHousekeeping(date?: string): Promise<CleaningTaskItem[]> {
  const query = date ? `?from_date=${date}&to_date=${date}` : "";
  return request(`/housekeeping${query}`);
}

export function getHousekeepingActivity(): Promise<CleaningTaskItem[]> {
  return request("/housekeeping/activity");
}

export function markClean(
  reservationId: string,
  taskType: CleaningTaskType,
  notes: string | null,
): Promise<CleaningTaskItem> {
  return request(`/housekeeping/${reservationId}/${taskType}/mark-clean`, {
    method: "POST",
    body: JSON.stringify({ notes }),
  });
}

export function markPending(reservationId: string, taskType: CleaningTaskType): Promise<CleaningTaskItem> {
  return request(`/housekeeping/${reservationId}/${taskType}/mark-pending`, { method: "POST" });
}

export function getHousekeepingCleanerLink(): Promise<{ token: string }> {
  return request("/housekeeping/cleaner-link");
}

export function updateReservationCheckInTime(id: string, time: string | null): Promise<Reservation> {
  return request(`/reservations/${id}`, {
    method: "PATCH",
    body: JSON.stringify({ check_in_time: time }),
  });
}

export function updateReservationCheckOutTime(id: string, time: string | null): Promise<Reservation> {
  return request(`/reservations/${id}`, {
    method: "PATCH",
    body: JSON.stringify({ check_out_time: time }),
  });
}

// Public, token-gated - no session cookie needed, matches how a cleaner
// actually reaches this (a bookmarked link, not a login). Scoped to one
// day at a time, matching the cleaner page's prev/next-day navigation.
export function getCleanerHousekeeping(token: string, date: string): Promise<CleaningTaskItem[]> {
  return request(`/housekeeping-cleaner?token=${encodeURIComponent(token)}&date=${date}`);
}

export function markCleanerClean(
  reservationId: string,
  taskType: CleaningTaskType,
  token: string,
): Promise<CleaningTaskItem> {
  return request(
    `/housekeeping-cleaner/${reservationId}/${taskType}/mark-clean?token=${encodeURIComponent(token)}`,
    { method: "POST" },
  );
}

export function markCleanerPending(
  reservationId: string,
  taskType: CleaningTaskType,
  token: string,
): Promise<CleaningTaskItem> {
  return request(
    `/housekeeping-cleaner/${reservationId}/${taskType}/mark-pending?token=${encodeURIComponent(token)}`,
    { method: "POST" },
  );
}

export function resolveSharedQueueItem(
  id: string,
  input: { apartment_id?: string | null; note?: string | null },
): Promise<SharedResolveResult> {
  return request(`/shared-queue/${id}/resolve`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function getChannelListings(): Promise<ChannelListing[]> {
  return request("/channel-listings");
}

export function createChannelListing(input: ChannelListingCreateInput): Promise<ChannelListing> {
  return request("/channel-listings", { method: "POST", body: JSON.stringify(input) });
}

export function updateChannelListing(
  id: string,
  input: ChannelListingUpdateInput,
): Promise<ChannelListing> {
  return request(`/channel-listings/${id}`, { method: "PATCH", body: JSON.stringify(input) });
}

export function syncChannelListing(id: string): Promise<FeedSyncResult> {
  return request(`/channel-listings/${id}/sync`, { method: "POST" });
}

export function calendarExportUrl(listingId: string, exportToken: string): string {
  return `${BASE_URL}/channel-listings/${listingId}/calendar.ics?token=${exportToken}`;
}

export function getSharedGroups(): Promise<SharedInventoryGroup[]> {
  return request("/shared-groups");
}

export function updateSharedGroup(
  id: string,
  input: { feed_url?: string | null; active?: boolean | null },
): Promise<SharedInventoryGroup> {
  return request(`/shared-groups/${id}`, { method: "PATCH", body: JSON.stringify(input) });
}

export function syncSharedGroup(id: string): Promise<FeedSyncResult> {
  return request(`/shared-groups/${id}/sync`, { method: "POST" });
}

export function getAvailability(checkIn: string, checkOut: string): Promise<Apartment[]> {
  return request(`/book/availability?check_in=${checkIn}&check_out=${checkOut}`);
}

export function submitBookingRequest(input: BookingRequestSubmitInput): Promise<BookingRequest> {
  return request("/book/requests", { method: "POST", body: JSON.stringify(input) });
}

export function getBookingRequests(): Promise<BookingRequest[]> {
  return request("/booking-requests");
}

export function approveBookingRequest(id: string): Promise<Reservation> {
  return request(`/booking-requests/${id}/approve`, { method: "POST" });
}

export function rejectBookingRequest(id: string, reason: string | null): Promise<BookingRequest> {
  return request(`/booking-requests/${id}/reject`, { method: "POST", body: JSON.stringify({ reason }) });
}

export function getOwnerLedger(options?: { fromDate?: string; toDate?: string }): Promise<OwnerLedgerGroup[]> {
  const params = new URLSearchParams();
  if (options?.fromDate) params.set("from_date", options.fromDate);
  if (options?.toDate) params.set("to_date", options.toDate);

  const query = params.toString();
  return request(`/owner-ledger${query ? `?${query}` : ""}`);
}

// Admin-only management of owner portal logins.
export function getOwnerAccounts(): Promise<OwnerAccount[]> {
  return request("/owner-accounts");
}

export function setOwnerCredentials(
  ownerId: string,
  username: string,
  password: string,
): Promise<OwnerAccount> {
  return request(`/owner-accounts/${ownerId}/set-credentials`, {
    method: "POST",
    body: JSON.stringify({ username, password }),
  });
}

export function updateOwnerAccountActive(ownerId: string, active: boolean): Promise<OwnerAccount> {
  return request(`/owner-accounts/${ownerId}`, { method: "PATCH", body: JSON.stringify({ active }) });
}

// Only succeeds for an owner with zero apartments assigned (see the
// endpoint's own docstring) - for tidying up a mistyped duplicate, not for
// removing a real owner still in use.
export function deleteOwnerAccount(ownerId: string): Promise<void> {
  return request(`/owner-accounts/${ownerId}`, { method: "DELETE" });
}

// The owner portal itself - a completely separate session/cookie from the
// staff login above (see owner_auth.py's module docstring), so these never
// touch the shared `request()` credentials in a way that could cross over.
export function ownerLogin(username: string, password: string): Promise<OwnerSessionResult> {
  return request("/owner/login", { method: "POST", body: JSON.stringify({ username, password }) });
}

export function ownerLogout(): Promise<OwnerSessionResult> {
  return request("/owner/logout", { method: "POST" });
}

export function getOwnerSession(): Promise<OwnerSessionResult> {
  return request("/owner/session");
}

export function getOwnPortalLedger(): Promise<OwnerLedgerGroup[]> {
  return request("/owner/ledger");
}

export { ApiError };
