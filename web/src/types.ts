export type OwnershipModel = "MANAGED_FOR_OWNER" | "CO_OWNED";
export type Channel = "BOOKING" | "AIRBNB" | "DIRECT";
export type ReservationStatus = "ACTIVE" | "CANCELLED";
export type ImportItemStatus = "PENDING" | "RESOLVED" | "DISMISSED";
export type UserRole = "MANAGER" | "ADMIN";

export type User = {
  id: string;
  username: string;
  display_name: string;
  role: UserRole;
};

export type SessionResult = {
  authenticated: boolean;
  user: User | null;
};

export type Organization = {
  id: string;
  name: string;
  ownership_model: OwnershipModel;
};

export type Owner = {
  id: string;
  name: string;
};

export type Apartment = {
  id: string;
  code: string;
  organization: Organization;
  owner: Owner | null;
  description: string | null;
  nightly_price: string | null;
  currency: string | null;
};

export type ApartmentUpdateInput = {
  description?: string | null;
  nightly_price?: number | null;
  currency?: string | null;
  owner_name?: string | null;
};

export type Reservation = {
  id: string;
  apartment_id: string;
  apartment_code: string;
  channel: Channel;
  external_reservation_id: string | null;
  check_in: string;
  check_out: string;
  // Manually entered once someone actually tells you the time - null until
  // then, never derived from a booking platform (which only gives a date).
  check_in_time: string | null;
  check_out_time: string | null;
  status: ReservationStatus;
  negotiated_by: string | null;
  guest_name: string | null;
  notes: string | null;
  // Decimal fields serialize as strings (precision-safe), not JSON numbers.
  price: string | null;
  commission: string | null;
  currency: string | null;
  paid: boolean;
  amount_paid: string | null;
  breakfast: string | null;
  created_at: string;
  updated_at: string;
  cancelled_at: string | null;
};

export type ReservationCreateInput = {
  apartment_id: string;
  channel: Channel;
  check_in: string;
  check_out: string;
  external_reservation_id?: string | null;
  negotiated_by?: string | null;
  guest_name?: string | null;
  notes?: string | null;
  price?: number | null;
  commission?: number | null;
  currency?: string | null;
};

export type UnmatchedImportItem = {
  id: string;
  channel: Channel;
  external_reservation_id: string;
  check_in: string | null;
  check_out: string | null;
  guest_name: string | null;
  room_type_label: string | null;
  extranet_url: string | null;
  price: string | null;
  commission: string | null;
  currency: string | null;
  reason: string | null;
  status: ImportItemStatus;
  resolved_reservation_id: string | null;
  created_at: string;
};

export type GmailSyncResult = {
  messages_seen: number;
  queued_for_review: number;
  enriched: number;
  skipped: number;
  reasons: string[];
};

export type ApiConflictDetail = {
  message: string;
  conflicting_reservation_ids: string[];
};

export type DashboardSummary = {
  today: string;
  arrivals_today: Reservation[];
  departures_today: Reservation[];
  in_house: Reservation[];
  upcoming_arrivals: Reservation[];
  active_reservation_count: number;
  pending_kamm_review_count: number;
  channel_mix: Record<Channel, number>;
};

export type AuditAction =
  | "RESERVATION_CREATED"
  | "RESERVATION_UPDATED"
  | "RESERVATION_CANCELLED"
  | "KAMM_ITEM_RESOLVED"
  | "SHARED_ASSIGNMENT_RESOLVED"
  | "USER_ACCESS_TOGGLED";

export type AuditLogEntry = {
  id: number;
  action: AuditAction;
  entity_type: string;
  entity_id: string;
  summary: string;
  before_state: string | null;
  after_state: string | null;
  actor: string | null;
  created_at: string;
};

export type LoginEvent = {
  id: string;
  username: string;
  display_name: string;
  role: UserRole;
  created_at: string;
};

export type SharedDecision = "AUTO_ASSIGN" | "REVIEW" | "CONFLICT";

export type SharedApartmentOption = {
  apartment_id: string;
  apartment_code: string;
  available: boolean;
};

export type SharedQueueItem = {
  id: string;
  group_code: string;
  external_event_id: string;
  check_in: string;
  check_out: string;
  decision: SharedDecision;
  apartment_options: SharedApartmentOption[];
  automatic_apartment_code: string | null;
  raw_summary: string | null;
  created_at: string;
};

export type SharedResolveResult = {
  reservation_id: string;
  apartment_code: string;
  decision: SharedDecision;
};

export type ChannelListing = {
  id: string;
  apartment_id: string;
  apartment_code: string;
  channel: Channel;
  external_listing_id: string | null;
  feed_url: string | null;
  active: boolean;
  export_token: string;
};

export type ChannelListingCreateInput = {
  apartment_id: string;
  channel: Channel;
  external_listing_id?: string | null;
  feed_url?: string | null;
  active?: boolean;
};

export type ChannelListingUpdateInput = {
  external_listing_id?: string | null;
  feed_url?: string | null;
  active?: boolean;
};

export type SharedInventoryGroup = {
  id: string;
  code: string;
  channel: Channel;
  feed_url: string | null;
  active: boolean;
  apartment_codes: string[];
};

export type Guest = {
  id: string;
  full_name: string | null;
  phone: string | null;
  email: string | null;
  reservation_count: number;
};

export type GuestUpdateInput = {
  phone?: string | null;
  email?: string | null;
};

export type CleaningStatus = "PENDING" | "DONE";

export type CleaningTaskType = "ARRIVAL" | "DEPARTURE" | "INTERIM";

export type CleaningTaskItem = {
  reservation_id: string;
  task_type: CleaningTaskType;
  apartment_id: string;
  apartment_code: string;
  task_date: string;
  guest_name: string | null;
  hour: string | null;
  status: CleaningStatus;
  notes: string | null;
  completed_at: string | null;
};

export type SyncJobType =
  | "CHANNEL_LISTING_ICAL"
  | "SHARED_GROUP_ICAL"
  | "KAMM_GMAIL"
  | "AIRBNB_GMAIL";

export type SyncRunStatus = "SUCCESS" | "FAILED";

export type SyncRun = {
  id: string;
  job_type: SyncJobType;
  target_label: string | null;
  status: SyncRunStatus;
  summary: string;
  error_message: string | null;
  started_at: string;
  finished_at: string;
};

export type FeedSyncResult = {
  events_seen: number;
  created: number;
  updated: number;
  cancelled: number;
  unchanged: number;
  removed_from_queue: number;
  skipped: string[];
  warnings: string[];
};

export type SyncHealth = {
  job_type: SyncJobType;
  last_status: SyncRunStatus | null;
  last_finished_at: string | null;
  last_summary: string | null;
  failures_last_24h: number;
};

export type UserAccount = {
  id: string;
  username: string;
  display_name: string;
  role: UserRole;
  active: boolean;
  has_action_password: boolean;
  has_secondary_password: boolean;
};

export type BookingRequestStatus = "PENDING" | "APPROVED" | "REJECTED";

export type BookingRequest = {
  id: string;
  apartment_id: string;
  apartment_code: string;
  check_in: string;
  check_out: string;
  guest_name: string;
  guest_phone: string | null;
  guest_email: string | null;
  notes: string | null;
  status: BookingRequestStatus;
  resolved_reservation_id: string | null;
  created_at: string;
};

export type BookingRequestSubmitInput = {
  apartment_id: string;
  check_in: string;
  check_out: string;
  guest_name: string;
  guest_phone?: string | null;
  guest_email?: string | null;
  notes?: string | null;
};

export type OversightSummary = {
  recent_activity: AuditLogEntry[];
  sync_health: SyncHealth[];
  pending_kamm_review_count: number;
  pending_shared_queue_count: number;
  pending_housekeeping_count: number;
  unpaid_reservation_count: number;
  active_reservation_count: number;
  total_apartments: number;
  total_guests: number;
};

export type OwnerLedgerRow = {
  reservation_id: string;
  guest_name: string | null;
  check_in: string;
  check_out: string;
  nights: number;
  price: string | null;
  commission: string | null;
  breakfast: string | null;
  neto: string | null;
  owner_share: string | null;
  manager_share: string | null;
  currency: string | null;
};

export type OwnerLedgerGroup = {
  apartment_id: string;
  apartment_code: string;
  owner_name: string;
  rows: OwnerLedgerRow[];
};

export type OwnerAccount = {
  id: string;
  name: string;
  username: string | null;
  has_account: boolean;
  active: boolean;
  apartment_count: number;
};

export type OwnerPortalInfo = {
  id: string;
  name: string;
};

export type OwnerSessionResult = {
  authenticated: boolean;
  owner: OwnerPortalInfo | null;
};
