import enum


class OwnershipModel(str, enum.Enum):
    MANAGED_FOR_OWNER = "MANAGED_FOR_OWNER"
    CO_OWNED = "CO_OWNED"


class Channel(str, enum.Enum):
    BOOKING = "BOOKING"
    AIRBNB = "AIRBNB"
    DIRECT = "DIRECT"


class ReservationStatus(str, enum.Enum):
    ACTIVE = "ACTIVE"
    CANCELLED = "CANCELLED"


class SharedDecision(str, enum.Enum):
    AUTO_ASSIGN = "AUTO_ASSIGN"
    REVIEW = "REVIEW"
    CONFLICT = "CONFLICT"


class SyncAction(str, enum.Enum):
    CREATED = "CREATED"
    UPDATED = "UPDATED"
    CANCELLED = "CANCELLED"
    NO_CHANGE = "NO_CHANGE"


class ImportItemStatus(str, enum.Enum):
    PENDING = "PENDING"
    RESOLVED = "RESOLVED"
    DISMISSED = "DISMISSED"


class AuditAction(str, enum.Enum):
    RESERVATION_CREATED = "RESERVATION_CREATED"
    RESERVATION_UPDATED = "RESERVATION_UPDATED"
    RESERVATION_CANCELLED = "RESERVATION_CANCELLED"
    KAMM_ITEM_RESOLVED = "KAMM_ITEM_RESOLVED"
    KAMM_ITEM_DISMISSED = "KAMM_ITEM_DISMISSED"
    KAMM_ITEM_REOPENED = "KAMM_ITEM_REOPENED"
    SHARED_ASSIGNMENT_RESOLVED = "SHARED_ASSIGNMENT_RESOLVED"
    USER_ACCESS_TOGGLED = "USER_ACCESS_TOGGLED"
    BOOKING_REQUEST_APPROVED = "BOOKING_REQUEST_APPROVED"
    BOOKING_REQUEST_REJECTED = "BOOKING_REQUEST_REJECTED"


class UserRole(str, enum.Enum):
    MANAGER = "MANAGER"
    ADMIN = "ADMIN"


class SyncJobType(str, enum.Enum):
    CHANNEL_LISTING_ICAL = "CHANNEL_LISTING_ICAL"
    SHARED_GROUP_ICAL = "SHARED_GROUP_ICAL"
    KAMM_GMAIL = "KAMM_GMAIL"
    AIRBNB_GMAIL = "AIRBNB_GMAIL"


class SyncRunStatus(str, enum.Enum):
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"


class CleaningStatus(str, enum.Enum):
    PENDING = "PENDING"
    DONE = "DONE"


class CleaningTaskType(str, enum.Enum):
    ARRIVAL = "ARRIVAL"
    DEPARTURE = "DEPARTURE"
    INTERIM = "INTERIM"


class BookingRequestStatus(str, enum.Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
