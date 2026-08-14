"""Conservative apartment matching for KAMM Booking reservations.

Project notes are explicit: there is no confirmed mapping from a Booking
room-type label (e.g. "One Bedroom Apartment", "Love Apartment") to a
specific KAMM apartment number (76, 77, 78, 92, 28, 29) - several units
share the same category. Inventing that mapping would violate the
never-assign-by-guessing rule, so this matcher only ever returns a match
when the booking text contains an apartment code unambiguously (e.g. the
property has literally named the room "76" on Booking, which does happen
in practice even when the *category* label doesn't disambiguate). Anything
else falls back to REVIEW with the raw label attached for an operator.

NOTE: Booking's actual notification email carries no room-type text at all
(see booking_notification.py / kamm_import.py), so this isn't wired into
the automated email pipeline. It stays here as a standalone helper for
whatever text an operator does have when resolving a queued item - e.g.
something pasted from the Booking extranet page.
"""

from __future__ import annotations

import dataclasses
import re

from gs_pms.seed import KAMM_APARTMENT_CODES

_CODE_PATTERNS = {code: re.compile(rf"\b{re.escape(code)}\b") for code in KAMM_APARTMENT_CODES}


@dataclasses.dataclass
class KammMatchResult:
    matched: bool
    apartment_code: str | None
    candidate_codes: list[str]
    reason: str


def match_kamm_apartment(*text_fragments: str | None) -> KammMatchResult:
    haystack = " ".join(fragment for fragment in text_fragments if fragment)

    found = [code for code, pattern in _CODE_PATTERNS.items() if pattern.search(haystack)]

    if len(found) == 1:
        return KammMatchResult(
            matched=True,
            apartment_code=found[0],
            candidate_codes=found,
            reason=f"Apartment code '{found[0]}' found unambiguously in the booking text.",
        )

    if not found:
        return KammMatchResult(
            matched=False,
            apartment_code=None,
            candidate_codes=[],
            reason=(
                "No KAMM apartment code found in the booking text. The room-type label "
                "alone is not a confirmed mapping to a specific apartment - needs manual "
                "assignment."
            ),
        )

    return KammMatchResult(
        matched=False,
        apartment_code=None,
        candidate_codes=found,
        reason=f"Multiple possible apartment codes found ({', '.join(found)}) - ambiguous.",
    )
