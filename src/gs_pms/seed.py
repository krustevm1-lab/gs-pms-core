"""Seeds the confirmed portfolio: 11 AMM + 6 KAMM apartments (17 total, A54 active).

Source: project brief + live verification against the production app's
Reservations apartment filter (2026-08-14). See project memory
gs-pms-domain-model.
"""

from __future__ import annotations

import os

from sqlalchemy.orm import Session

from gs_pms.api.auth import hash_password
from gs_pms.domain.enums import Channel, OwnershipModel, UserRole
from gs_pms.domain.models import Apartment, Organization, SharedInventoryGroup, User

AMM_APARTMENT_CODES = [
    "7065", "C22", "C26", "G2", "G6", "G14", "A2", "A5", "A54", "A61", "A87",
]

KAMM_APARTMENT_CODES = ["76", "77", "78", "92", "28", "29"]


def seed_portfolio(session: Session) -> None:
    amm = Organization(name="AMM 95 EOOD", ownership_model=OwnershipModel.MANAGED_FOR_OWNER)
    kamm = Organization(name="KAMM 2000 EOOD", ownership_model=OwnershipModel.CO_OWNED)

    session.add_all([amm, kamm])
    session.flush()

    amm_apartments = {
        code: Apartment(code=code, organization_id=amm.id) for code in AMM_APARTMENT_CODES
    }
    kamm_apartments = {
        code: Apartment(code=code, organization_id=kamm.id) for code in KAMM_APARTMENT_CODES
    }

    session.add_all([*amm_apartments.values(), *kamm_apartments.values()])
    session.flush()

    g2_g6_group = SharedInventoryGroup(
        code="AIRBNB-G2-G6",
        channel=Channel.AIRBNB,
        apartments=[amm_apartments["G2"], amm_apartments["G6"]],
    )

    session.add(g2_g6_group)
    session.flush()


def seed_users(session: Session) -> None:
    """Creates the two named accounts (Manager, Admin) from env passwords.

    Idempotent by design (called from init_and_seed_if_empty, gated on the
    users table being empty) - safe to call once and never again, since it
    would otherwise reset real accounts back to whatever's in .env.
    """
    manager_password = os.environ.get("MANAGER_PASSWORD", "").strip()
    admin_password = os.environ.get("ADMIN_PASSWORD", "").strip()

    if not manager_password or not admin_password:
        raise RuntimeError(
            "MANAGER_PASSWORD and ADMIN_PASSWORD must both be set in .env to seed accounts."
        )

    session.add_all(
        [
            User(
                username="manager",
                display_name="Manager",
                role=UserRole.MANAGER,
                password_hash=hash_password(manager_password),
            ),
            User(
                username="admin",
                display_name="Admin",
                role=UserRole.ADMIN,
                password_hash=hash_password(admin_password),
            ),
        ]
    )
    session.flush()
