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
