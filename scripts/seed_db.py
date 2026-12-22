"""Idempotent PostgreSQL/SQLAlchemy database seeder for Context Sentinel."""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

from passlib.context import CryptContext
from sqlalchemy import select
from sqlalchemy.orm import Session

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from api.database import SessionLocal
from api.models import (
    Account,
    Counterparty,
    Customer,
    Device,
    Event,
    FlaggedEntity,
    IPAddress,
    User,
)
from data.generate_data import OUTPUT_PATH, generate_dataset

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

DEMO_USERS = [
    {
        "username": "analyst",
        "email": "analyst@contextsentinel.local",
        "full_name": "Aarav Mehta (Tier-1 Analyst)",
        "password": "SentinelAnalyst!2026",
        "role": "analyst",
    },
    {
        "username": "investigator",
        "email": "investigator@contextsentinel.local",
        "full_name": "Diya Nair (Senior Investigator)",
        "password": "SentinelInvestigator!2026",
        "role": "investigator",
    },
    {
        "username": "risk_lead",
        "email": "risk_lead@contextsentinel.local",
        "full_name": "Rohan Kulkarni (Risk & FDE Lead)",
        "password": "SentinelLead!2026",
        "role": "risk_lead",
    },
]


def _dt(value: str) -> datetime:
    return datetime.fromisoformat(value)


def seed_database(db: Session, dataset: dict | None = None) -> dict[str, int]:
    """Idempotently seed RBAC users and all synthetic entities + events."""
    if dataset is None:
        if OUTPUT_PATH.exists():
            dataset = json.loads(OUTPUT_PATH.read_text(encoding="utf-8"))
        else:
            dataset = generate_dataset(seed=42, write_file=True)

    # 1. Seed 3 RBAC demo users
    users_added = 0
    for u in DEMO_USERS:
        existing = db.scalar(select(User).where(User.username == u["username"]))
        if existing is None:
            db.add(
                User(
                    username=u["username"],
                    email=u["email"],
                    full_name=u["full_name"],
                    hashed_password=pwd_context.hash(u["password"]),
                    role=u["role"],
                    is_active=True,
                )
            )
            users_added += 1
        else:
            existing.email = u["email"]
            existing.full_name = u["full_name"]
            existing.role = u["role"]
            existing.is_active = True

    # 2. Seed customers
    for row in dataset["customers"]:
        db.merge(
            Customer(
                customer_id=row["customer_id"],
                full_name=row["full_name"],
                email=row["email"],
                phone=row["phone"],
                segment=row["segment"],
                home_country=row["home_country"],
                home_city=row["home_city"],
                kyc_tier=row["kyc_tier"],
                risk_segment_prior=row["risk_segment_prior"],
                scenario_tag=row["scenario_tag"],
                is_planted_fraud=row["is_planted_fraud"],
                created_at=_dt(row["created_at"]),
            )
        )

    # 3. Seed accounts
    for row in dataset["accounts"]:
        db.merge(
            Account(
                account_id=row["account_id"],
                customer_id=row["customer_id"],
                account_number_masked=row["account_number_masked"],
                account_number_full=row["account_number_full"],
                account_type=row["account_type"],
                currency=row["currency"],
                balance=row["balance"],
                status=row["status"],
                opened_at=_dt(row["opened_at"]),
            )
        )

    # 4. Seed devices
    for row in dataset["devices"]:
        db.merge(
            Device(
                device_id=row["device_id"],
                device_fingerprint=row["device_fingerprint"],
                os_type=row["os_type"],
                device_model=row["device_model"],
                is_emulator=row["is_emulator"],
                first_seen_at=_dt(row["first_seen_at"]),
            )
        )

    # 5. Seed IPs
    for row in dataset["ips"]:
        db.merge(
            IPAddress(
                ip_id=row["ip_id"],
                ip_address=row["ip_address"],
                country_code=row["country_code"],
                city=row["city"],
                asn=row["asn"],
                is_vpn=row["is_vpn"],
                is_datacenter=row["is_datacenter"],
                first_seen_at=_dt(row["first_seen_at"]),
            )
        )

    # 6. Seed counterparties
    for row in dataset["counterparties"]:
        db.merge(
            Counterparty(
                counterparty_id=row["counterparty_id"],
                name=row["name"],
                counterparty_type=row["counterparty_type"],
                country_code=row["country_code"],
                bank_code=row["bank_code"],
                is_super_node_candidate=row["is_super_node_candidate"],
                created_at=_dt(row["created_at"]),
            )
        )

    # 7. Seed flagged entities
    for row in dataset["flagged_entities"]:
        db.merge(
            FlaggedEntity(
                flagged_id=row["flagged_id"],
                entity_type=row["entity_type"],
                entity_id=row["entity_id"],
                flag_reason=row["flag_reason"],
                severity=row["severity"],
                source=row["source"],
                flagged_at=_dt(row["flagged_at"]),
            )
        )

    db.flush()

    # 8. Seed events idempotently (upsert existing & add missing)
    existing_event_ids = set(db.scalars(select(Event.event_id)).all())
    events_added = 0
    for row in dataset["events"]:
        evt_obj = Event(
            event_id=row["event_id"],
            customer_id=row["customer_id"],
            account_id=row["account_id"],
            device_id=row["device_id"],
            ip_id=row["ip_id"],
            counterparty_id=row["counterparty_id"],
            event_type=row["event_type"],
            amount=row["amount"],
            currency=row["currency"],
            channel=row["channel"],
            country_code=row["country_code"],
            city=row["city"],
            is_new_device=row["is_new_device"],
            is_new_ip=row["is_new_ip"],
            is_new_counterparty=row["is_new_counterparty"],
            is_vpn=row["is_vpn"],
            event_time=_dt(row["event_time"]),
            observed_at=_dt(row["observed_at"]),
            metadata_json=row["metadata_json"],
            is_fraud_signal_gt=row["is_fraud_signal_gt"],
        )
        if row["event_id"] in existing_event_ids:
            db.merge(evt_obj)
        else:
            db.add(evt_obj)
            events_added += 1

    db.commit()
    return {
        "users_total": len(DEMO_USERS),
        "users_added": users_added,
        "customers_total": len(dataset["customers"]),
        "events_total": len(dataset["events"]),
        "events_added": events_added,
    }


def main() -> None:
    with SessionLocal() as db:
        stats = seed_database(db)
    print(f"Seed complete: {stats}")


if __name__ == "__main__":
    main()
