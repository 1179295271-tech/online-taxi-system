"""Run explicitly against a disposable MySQL 8.4 DB: pytest mysql_tests -q.

Uses real concurrent connections and the same command/auth/eligibility services as HTTP.
This directory is intentionally outside the default SQLite test suite.
"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.modules.admin.models import VehicleType
from app.modules.auth.models import AuthSession, UserAccount
from app.modules.driver.models import DriverProfile, Vehicle
from app.modules.order.models import (
    DispatchOffer,
    OrderStatusLog,
    OutboxEvent,
    PaymentRecord,
    PromotionHold,
    RequestDedup,
    RideOrder,
    SettlementEntry,
    TripSample,
)
from app.seed import seed


@pytest.fixture(scope="session")
def environment():
    assert settings.app_env == "test", "Only run against an explicitly configured test database"
    engine = sa.create_engine(settings.database_url, pool_size=60, max_overflow=0, hide_parameters=True)
    assert engine.dialect.name == "mysql", "D03 concurrency requires MySQL 8.4"
    with engine.connect() as connection:
        version = connection.scalar(sa.text("SELECT VERSION()"))
        assert version.startswith("8.4."), version
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    command.check(config)
    seed()
    factory = sessionmaker(engine, expire_on_commit=False)
    ids = {"PASSENGER": [], "DRIVER": []}
    with factory.begin() as db:
        kind = db.scalar(sa.select(VehicleType).filter_by(code="DEMO"))
        for role, number in (("PASSENGER", 24), ("DRIVER", 50)):
            for i in range(number):
                account = UserAccount(
                    phone=f"197{1 if role == 'PASSENGER' else 2}{i:07d}",
                    role=role,
                    display_name=f"D03-{role}-{i}",
                    password_hash="test-only",
                    identity_status="APPROVED",
                )
                db.add(account)
                db.flush()
                session = AuthSession(
                    account_id=account.id,
                    session_version=0,
                    token_digest=uuid4().hex.ljust(64, "0"),
                    expires_at=datetime.now(UTC).replace(tzinfo=None) + timedelta(hours=1),
                )
                db.add(session)
                db.flush()
                ids[role].append((account.id, session.id))
                if role == "DRIVER":
                    driver = DriverProfile(
                        account_id=account.id, qualification_status="APPROVED", online=True
                    )
                    db.add(driver)
                    db.flush()
                    vehicle = Vehicle(
                        driver_id=driver.id,
                        vehicle_type_id=kind.id,
                        plate_no=f"D03TEST{i}",
                        approval_status="APPROVED",
                        enabled=True,
                    )
                    db.add(vehicle)
                    db.flush()
                    driver.active_vehicle_id = vehicle.id
        ids["kind"] = kind.id
    yield factory, ids
    with factory.begin() as db:
        db.execute(sa.update(DriverProfile).values(busy_order_id=None, pending_offer_id=None))
        db.execute(sa.delete(OutboxEvent))
        db.execute(sa.delete(OrderStatusLog))
        db.execute(sa.delete(DispatchOffer))
        db.execute(sa.delete(TripSample))
        db.execute(sa.delete(SettlementEntry))
        db.execute(sa.delete(PaymentRecord))
        db.execute(sa.delete(PromotionHold))
        db.execute(sa.delete(RideOrder))
        db.execute(
            sa.delete(RequestDedup).where(
                sa.or_(RequestDedup.action.like("order.%"), RequestDedup.action == "payment.initiate")
            )
        )
        # Retain the test accounts until the disposable DB is destroyed by the runner.
    engine.dispose()
