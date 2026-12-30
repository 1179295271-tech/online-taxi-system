"""D04 trusted internal observations. Caller locks accounts/driver/vehicle/order,
uses the same Session and commits. No public client supplies cumulative distance.
"""

import itertools
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from math import asin, cos, radians, sin, sqrt

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.http import BusinessError
from app.modules.auth.service import utcnow

from .models import OutboxEvent, RideOrder, TripSample
from .policies import payload_digest
from .read import naive, pk
from .schemas import BillingStatus, OrderStatus, PositionDTO

MAX_GAP_S = Decimal(30)
MAX_SPEED_M_S = Decimal(60)
END_FRESHNESS_S = Decimal(15)


def seconds(end: datetime, start: datetime) -> Decimal:
    delta = end - start
    return Decimal(delta.days * 86400 + delta.seconds) + Decimal(delta.microseconds) / 1000000


def distance_m(first: TripSample, position: PositionDTO) -> Decimal:
    lat1, lat2 = radians(float(first.latitude)), radians(position.latitude)
    dlat = lat2 - lat1
    dlon = radians(position.longitude - float(first.longitude))
    hav = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlon / 2) ** 2
    return Decimal(str(6371008.8 * 2 * asin(sqrt(min(1, hav))))).quantize(Decimal("0.001"))


@dataclass(frozen=True)
class ObservationReceipt:
    seq_no: int
    quality: str
    cumulative_m: Decimal
    replayed: bool = False


@dataclass(frozen=True)
class ObservationTotals:
    distance_m: Decimal | None
    duration_s: Decimal
    source: str | None
    quality: str
    reason: str | None


class TripObservationService:
    def record(
        self,
        db: Session,
        order_id: str,
        driver_id: str,
        seq_no: int,
        position: PositionDTO,
        *,
        trusted_cumulative_m: Decimal | None = None,
    ) -> ObservationReceipt:
        """C05 passes authorized, validated observations and a stable server sequence.

        trusted_cumulative_m is ONLY for an in-process trusted simulator in test/dev;
        it is never accepted by an HTTP command. REAL observations use geometry.
        """
        order = db.get(RideOrder, pk(db, order_id), populate_existing=True, with_for_update=True)
        if order is None or str(order.driver_id) != driver_id:
            raise BusinessError(404, "RESOURCE_NOT_FOUND", "履约订单不存在")
        if type(seq_no) is not int or not 0 <= seq_no <= 2**32 - 1:
            raise BusinessError(422, "INVALID_ARGUMENT", "观测序号须为非负整数")
        if (position.source == "SIMULATED" and settings.app_env == "production") or (
            trusted_cumulative_m is not None
            and (position.source != "SIMULATED" or settings.app_env == "production")
        ):
            raise BusinessError(422, "INVALID_OBSERVATION_SOURCE", "当前环境不接受模拟计费观测")
        if trusted_cumulative_m is not None and (
            not trusted_cumulative_m.is_finite()
            or trusted_cumulative_m < 0
            or trusted_cumulative_m > Decimal("999999999.999")
        ):
            raise BusinessError(422, "INVALID_ARGUMENT", "模拟累计距离无效")
        sampled, received = naive(position.collected_at), naive(position.received_at)
        digest = payload_digest(
            {
                "order_id": order_id,
                "driver_id": driver_id,
                "seq_no": seq_no,
                "longitude": position.longitude,
                "latitude": position.latitude,
                "coord_system": position.coord_system,
                "source": position.source,
                "sampled_at": sampled.isoformat(timespec="milliseconds"),
                "trusted_cumulative_m": format(trusted_cumulative_m.normalize(), "f")
                if trusted_cumulative_m is not None
                else None,
            }
        )
        existing = db.scalar(
            select(TripSample).filter_by(order_id=order.id, seq_no=seq_no).with_for_update()
        )
        if existing is not None:
            if existing.input_digest != digest:
                raise BusinessError(409, "OBSERVATION_CONFLICT", "同一观测序号不能用于不同内容")
            return ObservationReceipt(seq_no, existing.quality, existing.cumulative_m, True)
        if order.status != OrderStatus.IN_TRIP or order.started_at is None:
            raise BusinessError(409, "STATE_CONFLICT", "仅载客中可记录计费观测")
        if sampled < order.started_at:
            raise BusinessError(422, "INVALID_OBSERVATION_TIME", "开始前的接驾和等候不计入载客观测")
        previous = db.scalar(
            select(TripSample)
            .filter_by(order_id=order.id)
            .order_by(TripSample.seq_no.desc())
            .limit(1)
            .with_for_update()
        )
        if previous is not None and seq_no <= previous.seq_no:
            raise BusinessError(409, "OBSERVATION_CONFLICT", "观测序号必须递增")
        reasons = []
        if received > utcnow() + timedelta(seconds=5) or seconds(received, sampled) < -5:
            reasons.append("FUTURE_SAMPLE")
        if seconds(received, sampled) > END_FRESHNESS_S:
            reasons.append("DELAYED_SAMPLE")
        cumulative = Decimal(0) if previous is None else previous.cumulative_m
        if previous is None:
            if seq_no != 0 or seconds(sampled, order.started_at) > END_FRESHNESS_S:
                reasons.append("MISSING_START_BASELINE")
            if trusted_cumulative_m not in (None, Decimal(0)):
                reasons.append("NONZERO_START_BASELINE")
        else:
            elapsed = seconds(sampled, previous.sampled_at)
            if seq_no != previous.seq_no + 1:
                reasons.append("SEQUENCE_GAP")
            if elapsed <= 0:
                reasons.append("NON_MONOTONIC_TIME")
            elif elapsed > MAX_GAP_S:
                reasons.append("OBSERVATION_GAP")
            if previous.coord_system != position.coord_system:
                reasons.append("COORDINATE_SYSTEM_CHANGED")
            if previous.source != position.source:
                reasons.append("OBSERVATION_SOURCE_CHANGED")
            increment = (
                trusted_cumulative_m - cumulative
                if trusted_cumulative_m is not None
                else distance_m(previous, position)
            )
            if increment < 0:
                reasons.append("DISTANCE_REGRESSION")
            elif elapsed > 0 and increment / elapsed > MAX_SPEED_M_S:
                reasons.append("IMPLAUSIBLE_SPEED")
            else:
                cumulative += increment
        sample = TripSample(
            order_id=order.id,
            seq_no=seq_no,
            longitude=Decimal(str(position.longitude)),
            latitude=Decimal(str(position.latitude)),
            sampled_at=sampled,
            cumulative_m=cumulative.quantize(Decimal("0.001")),
            source=position.source,
            quality="SUSPECT" if reasons else "VALID",
            coord_system=position.coord_system,
            received_at=received,
            input_digest=digest,
        )
        db.add(sample)
        if reasons:
            order.billing_status = BillingStatus.REVIEW_REQUIRED
            order.billing_review_reason = ",".join(reasons)
            db.add(
                OutboxEvent(
                    event_key=f"observation:{order.id}:{seq_no}:review",
                    aggregate_id=order.id,
                    event_type="billing_review_required",
                    payload_json={
                        "order_id": str(order.id),
                        "seq_no": seq_no,
                        "version": order.version,
                        "reason_codes": reasons,
                    },
                )
            )
        db.flush()
        return ObservationReceipt(seq_no, sample.quality, sample.cumulative_m)

    def finalize(self, db: Session, order_id: str, ended_at: datetime) -> ObservationTotals:
        """Read totals while the caller holds the order lock; never commit or estimate distance."""
        order = db.get(RideOrder, pk(db, order_id))
        if order is None or order.status != OrderStatus.IN_TRIP or order.started_at is None:
            raise BusinessError(409, "STATE_CONFLICT", "当前订单不能冻结观测")
        end = naive(ended_at)
        duration = seconds(end, order.started_at)
        samples = db.scalars(
            select(TripSample).filter_by(order_id=order.id).order_by(TripSample.seq_no).with_for_update()
        ).all()
        reason = None
        if duration < 0:
            reason = "END_BEFORE_START"
        elif not samples:
            reason = "MISSING_OBSERVATIONS"
        else:
            first, last = samples[0], samples[-1]
            if any(
                sample.quality != "VALID" or sample.input_digest is None or sample.received_at is None
                for sample in samples
            ):
                reason = "SUSPECT_OBSERVATIONS"
            elif (
                first.seq_no != 0
                or first.cumulative_m != 0
                or not 0 <= seconds(first.sampled_at, order.started_at) <= END_FRESHNESS_S
            ):
                reason = "MISSING_START_BASELINE"
            elif not 0 <= seconds(end, last.sampled_at) <= END_FRESHNESS_S:
                reason = "STALE_END_OBSERVATION"
            elif len(samples) < 2 and duration > END_FRESHNESS_S:
                reason = "INSUFFICIENT_OBSERVATIONS"
            else:
                for previous, current in itertools.pairwise(samples):
                    gap = seconds(current.sampled_at, previous.sampled_at)
                    distance = current.cumulative_m - previous.cumulative_m
                    if (
                        current.seq_no != previous.seq_no + 1
                        or not 0 < gap <= MAX_GAP_S
                        or distance < 0
                        or distance / gap > MAX_SPEED_M_S
                        or current.source != first.source
                        or current.coord_system != first.coord_system
                    ):
                        reason = "INCONSISTENT_OBSERVATIONS"
                        break
            if settings.app_env == "production" and any(
                sample.source == "SIMULATED" for sample in samples
            ):
                reason = "SIMULATED_OBSERVATIONS_IN_PRODUCTION"
        return ObservationTotals(
            samples[-1].cumulative_m if samples else None,
            max(Decimal(0), duration),
            samples[-1].source if samples else None,
            "SUSPECT" if reason else "VALID",
            reason,
        )


trip_observations = TripObservationService()
