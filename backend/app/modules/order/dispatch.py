"""D09 order-side snapshots and handoff. Calculating a proposal never issues an offer."""

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from time import perf_counter

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.http import BusinessError
from app.modules.admin.models import VehicleType
from app.modules.auth.models import UserAccount
from app.modules.driver.models import DriverLocation, DriverProfile, QualificationSubmission, Vehicle
from app.modules.driver.service import LOCATION_FRESH, driver_eligibility, driver_locations
from app.modules.intelligent.dispatch import Candidate, Demand, Network, match
from app.modules.intelligent.eta import EtaService
from app.modules.intelligent.forest import load as load_eta_model
from app.modules.intelligent.hungarian import ALGORITHM, MAX_BATCH, WEIGHT_VERSION
from app.modules.intelligent.models import CityScenario, RoadNetwork, RouteQuote
from app.modules.intelligent.routing import RouteService
from app.modules.intelligent.schemas import DispatchResult, MatchedPair, PlaceDTO

from .models import DispatchOffer, RideOrder
from .ports import EligibilityRequest
from .provider_pickup import pickup_pairs
from .read import aware, naive
from .schedule_rules import TERMINAL, overlaps
from .service import issue_offers


@dataclass(frozen=True)
class Suggestion:
    order: Demand
    driver: Candidate
    pair: MatchedPair
    basis_version: str | None
    basis_until: datetime | None
    synthetic: bool
    calculated_at: datetime
    model_until: datetime | None = None
    model_pin: str | None = None

    def audit(self) -> dict:
        route, eta = self.pair.pickup_route, self.pair.pickup_eta
        return {
            "strategy": ALGORITHM,
            "weight_version": WEIGHT_VERSION,
            "calculated_at": self.calculated_at.isoformat(),
            "order_version": self.order.version,
            "driver_version": self.driver.version,
            "vehicle_id": str(self.driver.vehicle_id),
            "location_collected_at": aware(self.driver.collected_at).isoformat(),
            "location_source": self.driver.source,
            "simulated": self.synthetic,
            "network_version": route.network_version,
            "edge_ids": route.edge_ids,
            "from_node_id": route.from_node_id,
            "to_node_id": route.to_node_id,
            "eta_method": eta.method.value,
            "model_version": eta.model_version,
            "model_valid_until": self.model_until.isoformat() if self.model_until else None,
            "historical_basis_version": self.basis_version,
            "pickup_m": route.distance_m,
            "pickup_s": eta.duration_s,
            "rating": str(self.driver.rating),
            "load_s": float(self.driver.load_s),
            "cost": self.pair.cost,
        }


@dataclass
class Proposal:
    result: DispatchResult
    suggestions: tuple[Suggestion, ...]
    timings: dict[str, float]
    committed: int = 0
    retry_reason: str | None = None


def _orders(db: Session, now: datetime, limit: int, network_version: str | None = None) -> list[Demand]:
    query = (
        select(RideOrder, RoadNetwork.version_tag, RouteQuote.from_node_id)
        .join(RouteQuote, RouteQuote.id == RideOrder.quote_id)
        .join(RoadNetwork, RoadNetwork.id == RouteQuote.network_id)
        .join(UserAccount, UserAccount.id == RideOrder.passenger_id)
        .join(VehicleType, VehicleType.id == RideOrder.vehicle_type_id)
        .where(
            RideOrder.status == "DISPATCHING",
            RideOrder.driver_id.is_(None),
            ~select(DispatchOffer.id).where(DispatchOffer.pending_order_id == RideOrder.id).exists(),
            UserAccount.role == "PASSENGER",
            RideOrder.accept_deadline > now,
            UserAccount.status == "ACTIVE",
            VehicleType.enabled.is_(True),
        )
        .order_by(RideOrder.accept_deadline, RideOrder.id)
        .limit(limit)
    )
    query = query.where(
        RoadNetwork.version_tag == network_version
        if network_version
        else ~RoadNetwork.id.in_(select(CityScenario.network_id))
    )
    return [
        Demand(
            o.id,
            o.version,
            o.passenger_id,
            o.vehicle_type_id,
            o.quote_id,
            version,
            str(target),
            o.appointment_at or now,
            max(o.estimated_end_at, now),
        )
        for o, version, target in db.execute(query.execution_options(populate_existing=True))
    ]


def _workload(db: Session, ids: list[int], now: datetime) -> dict[int, Decimal]:
    """Seconds of actual fulfilment (acceptance to drop-off) intersecting the last two hours."""
    start = now - timedelta(hours=2)
    rows = db.execute(
        select(RideOrder.driver_id, RideOrder.accepted_at, RideOrder.ended_at)
        .where(
            RideOrder.driver_id.in_(ids),
            RideOrder.accepted_at < now,
            RideOrder.ended_at > start,
            ~RideOrder.quote_id.in_(
                select(RouteQuote.id).where(RouteQuote.network_id.in_(select(CityScenario.network_id)))
            ),
        )
        .order_by(RideOrder.driver_id, RideOrder.accepted_at)
    )
    loads = defaultdict(Decimal)
    last = {}
    for driver_id, accepted, ended in rows:
        left = max(accepted, last.get(driver_id, start))
        right = min(ended, now)
        if left < right:
            loads[driver_id] += Decimal(str((right - left).total_seconds()))
            last[driver_id] = right
    return loads


def _invalid_materials(db: Session, active: dict[int, int], *, locked: bool = False) -> set[int]:
    q = QualificationSubmission
    query = (
        select(q.account_id, q.material_type, q.vehicle_id, q.status)
        .where(q.account_id.in_(active), q.material_type.in_(("IDENTITY", "DRIVING", "VEHICLE")))
        .order_by(q.version_no.desc(), q.id.desc())
    )
    rows = db.execute(query.with_for_update(read=True) if locked else query)
    latest = {}
    for account, kind, vehicle, status in rows:
        if kind != "VEHICLE" or vehicle == active[account]:
            latest.setdefault((account, kind), status)
    return {account for (account, _), status in latest.items() if status != "APPROVED"}


def _drivers(
    db: Session, orders: list[Demand], now: datetime, driver_ids: set[int] | None = None
) -> tuple[list[Candidate], dict[tuple[int, int], str]]:
    if not orders:
        return [], {}
    d, loc = DriverProfile, DriverLocation
    # Keep the joined ORM rows alive: C's inspect/latest can reuse the session identity map.
    query = (
        select(d, Vehicle, loc)
        .join(Vehicle, Vehicle.id == d.active_vehicle_id)
        .join(loc, loc.driver_id == d.id)
        .join(UserAccount, UserAccount.id == d.account_id)
        .where(
            d.online.is_(True),
            d.dispatch_preference.in_(("PLATFORM", "BOTH")),
            ~select(DispatchOffer.id).where(DispatchOffer.pending_driver_id == d.id).exists(),
            UserAccount.role == "DRIVER",
            d.busy_order_id.is_(None),
            d.pending_offer_id.is_(None),
            d.qualification_status == "APPROVED",
            d.rating.between(1, 5),
            UserAccount.status == "ACTIVE",
            UserAccount.identity_status == "APPROVED",
            Vehicle.driver_id == d.id,
            Vehicle.enabled.is_(True),
            Vehicle.approval_status == "APPROVED",
            Vehicle.vehicle_type_id.in_({o.vehicle_type_id for o in orders}),
            loc.coord_system == "GCJ02",
            loc.collected_at.between(now - LOCATION_FRESH, now),
            loc.received_at.between(now - LOCATION_FRESH, now),
            loc.source.in_(["REAL"] if settings.app_env == "production" else ["REAL", "SIMULATED"]),
        )
        .order_by(d.id)
        .limit(1000)
    )
    if driver_ids is not None:
        query = query.where(d.id.in_(driver_ids))
    else:
        scene_drivers = {
            entry["driver_id"]
            for fleet in db.scalars(select(CityScenario.fleet_json))
            for entry in fleet
        }
        query = query.where(~d.id.in_(scene_drivers), ~UserAccount.phone.like("SIM-%"))
    rows = db.execute(query.execution_options(populate_existing=True)).all()
    if not rows:
        return [], {}
    invalid = _invalid_materials(db, {driver.account_id: v.id for driver, v, _ in rows})
    loads = _workload(db, [driver.id for driver, _, _ in rows], now)
    result = []
    for driver, vehicle, _ in rows:
        if driver.account_id in invalid:
            continue
        # C inspects the current account/profile/vehicle slot. D evaluates each
        # reservation window below and C validates the exact winner again under lock.
        inspection = driver_eligibility.inspect(
            db,
            EligibilityRequest(
                driver_id=str(driver.id),
                vehicle_type_id=str(vehicle.vehicle_type_id),
                interval_start=aware(now),
                interval_end=aware(now),
            ),
        )
        if not inspection.eligible or inspection.vehicle_id != str(vehicle.id):
            continue
        position = driver_locations.latest(db, str(driver.id), as_of=now)
        if position is None:
            continue
        result.append(
            Candidate(
                driver.id,
                driver.version,
                driver.account_id,
                vehicle.id,
                vehicle.vehicle_type_id,
                PlaceDTO(
                    name="接驾起点",
                    longitude=position.longitude,
                    latitude=position.latitude,
                    coord_system=position.coord_system,
                ),
                position.source.value,
                naive(position.collected_at),
                naive(position.received_at),
                driver.rating,
                loads[driver.id],
            )
        )
        if len(result) == MAX_BATCH:
            break
    return result, _exclusions(db, orders, result)


def _occupied(db: Session, ids: set[int], *, locked: bool = False) -> dict:
    occupied = defaultdict(list)
    query = (
        select(RideOrder)
        .where(RideOrder.driver_id.in_(ids), RideOrder.status.not_in((*TERMINAL, "WAIT_PAYMENT")))
        .order_by(RideOrder.id)
        .execution_options(populate_existing=True)
    )
    for row in db.scalars(query.with_for_update(read=True) if locked else query):
        occupied[row.driver_id].append(
            (row.appointment_at or row.started_at or row.created_at, row.estimated_end_at)
        )
    return occupied


def _exclusions(
    db: Session, orders: list[Demand], drivers: list[Candidate]
) -> dict[tuple[int, int], str]:
    if not orders or not drivers:
        return {}
    ids = [d.driver_id for d in drivers]
    refused = set(
        db.execute(
            select(DispatchOffer.order_id, DispatchOffer.driver_id).where(
                DispatchOffer.order_id.in_([o.order_id for o in orders]),
                DispatchOffer.status.in_(("REJECTED", "TIMEOUT")),
            )
        ).tuples()
    )
    occupied = _occupied(db, set(ids))
    forbidden = {}
    for order in orders:
        for driver in drivers:
            pair = order.order_id, driver.driver_id
            if order.vehicle_type_id != driver.vehicle_type_id:
                forbidden[pair] = "VEHICLE_TYPE_MISMATCH"
            elif pair in refused:
                forbidden[pair] = "PREVIOUS_REJECTION_OR_TIMEOUT"
            elif any(overlaps(order.start, order.end, a, b) for a, b in occupied[driver.driver_id]):
                forbidden[pair] = "RESERVATION_CONFLICT"
    return forbidden


def _networks(db: Session, orders: list[Demand]) -> dict[str, Network]:
    result = {}
    production = settings.app_env == "production"
    for version in sorted({o.network for o in orders}):
        try:
            network, graph = RouteService.load(db, version)
        except BusinessError as exc:
            if exc.code != "ROUTE_UNAVAILABLE":
                raise
            continue
        synthetic = bool(network.region_json.get("synthetic"))
        if production and synthetic:
            continue
        eta = EtaService.from_history(
            version, network.region_json.get("historical"), production=production, db=db
        )
        provider = network.region_json.get("provider") == "AMAP"
        result[version] = Network(
            graph, eta, synthetic or bool(eta.basis and eta.basis.synthetic), provider
        )
    return result


class DispatchService:
    @staticmethod
    def propose(
        db: Session,
        now: datetime,
        limit: int = MAX_BATCH,
        *,
        network_version: str | None = None,
        driver_ids: set[int] | None = None,
    ) -> Proposal:
        if limit < 1:
            raise ValueError("limit must be positive")
        now = naive(now) if now.tzinfo else now
        start = perf_counter()
        orders = _orders(db, now, min(limit, MAX_BATCH), network_version)
        drivers, excluded = _drivers(db, orders, now, driver_ids)
        networks = _networks(db, orders) if drivers else {}
        timings = {"snapshot": perf_counter() - start}
        references = {}
        if any(n.provider for n in networks.values()):
            db.commit()
            references = pickup_pairs(orders, drivers, networks, excluded)
        result = match(
            orders, drivers, networks, excluded, aware(now), timings, reference_pairs=references
        )
        by_order = {str(o.order_id): o for o in orders}
        by_driver = {str(d.driver_id): d for d in drivers}
        suggestions = []
        for pair in result.matches:
            order, driver = by_order[pair.order_id], by_driver[pair.driver_id]
            network = networks[order.network]
            basis = network.eta.basis
            model = None
            if pair.pickup_eta.method == "RF":
                try:
                    model = load_eta_model(settings.eta_model_manifest, settings.eta_model_sha256)
                except (OSError, ValueError, TypeError, KeyError):
                    continue
                if model.manifest["model_version"] != pair.pickup_eta.model_version:
                    continue
            suggestions.append(
                Suggestion(
                    order,
                    driver,
                    pair,
                    basis.version if basis and model is None else None,
                    basis.valid_until if basis and model is None else None,
                    network.synthetic
                    or driver.source == "SIMULATED"
                    or bool(model and model.manifest["synthetic"]),
                    result.calculated_at,
                    model.valid_until if model else None,
                    settings.eta_model_sha256 if model else None,
                )
            )
        return Proposal(result, tuple(suggestions), timings)

    @staticmethod
    def commit(db: Session, plan: Proposal, clock: Callable[[], datetime]) -> list[dict]:
        """Only the order service writes offers, occupancy, status events and Outbox."""
        started = perf_counter()
        plan.committed, plan.retry_reason = 0, None
        try:
            if not plan.suggestions:
                return []
            verified, when = _review(db, plan.suggestions, clock)
            outcomes = issue_offers(db, verified, when)
            db.commit()
            plan.committed = len(outcomes)
            if len(outcomes) != len(plan.suggestions):
                plan.retry_reason = "SNAPSHOT_CHANGED"
            return outcomes
        except OperationalError as exc:
            db.rollback()
            if not exc.orig.args or exc.orig.args[0] not in (1205, 1213):
                raise
            plan.retry_reason = "LOCK_CONFLICT"
            return []
        except IntegrityError as exc:
            db.rollback()
            if not any(
                key in str(exc.orig)
                for key in ("uq_offer_pending", "pending_driver_id", "pending_order_id")
            ):
                raise
            plan.retry_reason = "PENDING_CONFLICT"
            return []
        except BusinessError as exc:
            db.rollback()
            if exc.code != "STATE_CONFLICT":
                raise
            plan.retry_reason = exc.code
            return []
        except Exception:
            db.rollback()
            raise
        finally:
            plan.timings["commit"] = perf_counter() - started


def _lock_rows(db: Session, model, keys: set[int]) -> dict:
    query = (
        select(model)
        .where(model.id.in_(keys))
        .order_by(model.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return {row.id: row for row in db.scalars(query)}


def _review(
    db: Session, suggestions: tuple[Suggestion, ...], clock: Callable[[], datetime]
) -> tuple[list, datetime]:
    """Acquire entire sets in D03 lock order. Never follow a changed relationship."""
    order_ids = {s.order.order_id for s in suggestions}
    driver_ids = {s.driver.driver_id for s in suggestions}
    accounts = _lock_rows(
        db,
        UserAccount,
        {s.order.passenger_id for s in suggestions} | {s.driver.account_id for s in suggestions},
    )
    drivers = _lock_rows(db, DriverProfile, driver_ids)
    vehicles = _lock_rows(db, Vehicle, {s.driver.vehicle_id for s in suggestions})
    orders = _lock_rows(db, RideOrder, order_ids)
    previous = db.execute(
        select(
            DispatchOffer.order_id, DispatchOffer.driver_id, DispatchOffer.round_no, DispatchOffer.status
        )
        .where(DispatchOffer.order_id.in_(order_ids))
        .order_by(DispatchOffer.id)
        .with_for_update()
    )
    sequence = defaultdict(int)
    pending, excluded = set(), set()
    for oid, did, seq, status in previous:
        sequence[oid] = max(sequence[oid], seq)
        if status == "PENDING":
            pending.add(oid)
        if status in ("TIMEOUT", "REJECTED"):
            excluded.add((oid, did))
    locations = {
        row.driver_id: row
        for row in db.scalars(
            select(DriverLocation)
            .where(DriverLocation.driver_id.in_(driver_ids))
            .order_by(DriverLocation.driver_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    }
    invalid = _invalid_materials(
        db, {s.driver.account_id: s.driver.vehicle_id for s in suggestions}, locked=True
    )
    types = set(
        db.scalars(
            select(VehicleType.id)
            .where(
                VehicleType.id.in_({s.order.vehicle_type_id for s in suggestions}),
                VehicleType.enabled.is_(True),
            )
            .order_by(VehicleType.id)
            .with_for_update(read=True)
        )
    )
    networks = set(
        db.scalars(
            select(RoadNetwork.version_tag)
            .where(
                RoadNetwork.version_tag.in_({s.order.network for s in suggestions}),
                RoadNetwork.enabled.is_(True),
            )
            .order_by(RoadNetwork.id)
            .with_for_update(read=True)
        )
    )
    windows = _occupied(db, driver_ids, locked=True)
    now = clock()
    if now.tzinfo:
        now = naive(now)
    verified = []
    for item in suggestions:
        demand, candidate = item.order, item.driver
        oid, did = demand.order_id, candidate.driver_id
        order, driver = orders.get(oid), drivers.get(did)
        vehicle = vehicles.get(candidate.vehicle_id)
        location = locations.get(did)
        account = accounts.get(candidate.account_id)
        passenger = accounts.get(demand.passenger_id)
        if (
            order is None
            or order.status != "DISPATCHING"
            or order.version != demand.version
            or order.passenger_id != demand.passenger_id
            or order.quote_id != demand.quote_id
            or order.driver_id is not None
            or order.vehicle_type_id != demand.vehicle_type_id
            or order.accept_deadline <= now
            or oid in pending
            or (oid, did) in excluded
            or order.vehicle_type_id not in types
            or demand.network not in networks
            or passenger is None
            or passenger.role != "PASSENGER"
            or passenger.status != "ACTIVE"
            or account is None
            or account.role != "DRIVER"
            or account.status != "ACTIVE"
            or account.identity_status != "APPROVED"
            or account.id in invalid
            or driver is None
            or driver.account_id != account.id
            or driver.version != candidate.version
            or driver.dispatch_preference not in ("PLATFORM", "BOTH")
            or driver.rating != candidate.rating
            or vehicle is None
            or driver.active_vehicle_id != vehicle.id
            or vehicle.driver_id != did
        ):
            continue
        if (
            location is None
            or location.coord_system != "GCJ02"
            or location.source != candidate.source
            or location.collected_at != candidate.collected_at
            or location.received_at != candidate.received_at
            or not now - LOCATION_FRESH <= location.collected_at <= now
            or not now - LOCATION_FRESH <= location.received_at <= now
            or float(location.longitude) != candidate.position.longitude
            or float(location.latitude) != candidate.position.latitude
            or (settings.app_env == "production" and item.synthetic)
            or (
                item.basis_until and item.pair.pickup_route.distance_m and aware(now) >= item.basis_until
            )
            or (item.model_until and aware(now) >= item.model_until)
            or (item.model_pin and settings.eta_model_sha256 != item.model_pin)
        ):
            continue
        start, end = order.appointment_at or now, max(now, order.estimated_end_at)
        if any(overlaps(start, end, a, b) for a, b in windows[did]):
            continue
        check = driver_eligibility.validate_locked(
            db,
            EligibilityRequest(
                driver_id=str(did),
                vehicle_type_id=str(order.vehicle_type_id),
                interval_start=aware(start),
                interval_end=aware(end),
            ),
        )
        if check.eligible and check.vehicle_id == str(vehicle.id):
            verified.append((order, driver, sequence[oid] + 1, item.audit()))
    return verified, now
