"""D02 price accuracy, ETA validity and authenticated persisted quote integration."""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

from app.core.config import settings
from app.db.session import SessionLocal
from app.main import app
from app.modules.admin.models import VehicleType
from app.modules.admin.service import rule_catalog
from app.modules.intelligent.eta import EtaService, HistoricalBasis
from app.modules.intelligent.models import RoadNetwork, RouteQuote
from app.modules.intelligent.routing import RouteService
from app.modules.intelligent.schemas import SegmentType
from app.modules.order.fare import FareService
from app.modules.order.ports import PricingSnapshot
from app.modules.order.schemas import QuoteDTO
from app.seed import DEMO_PASSWORD

client = TestClient(app)
API = "/api/v1"


def test_published_api_keeps_quote_review_driver_and_trip_contracts():
    """Regenerate shared artifacts after merging dev; retain both modules' API."""
    root = Path(__file__).resolve().parents[2]
    spec = json.loads((root / "docs/api/openapi.json").read_text("utf8"))
    assert spec == app.openapi()
    for path, method in [
        ("/api/v1/quotes", "post"),
        ("/api/v1/drivers/me/materials", "post"),
        ("/api/v1/admin/qualifications", "post"),
        ("/api/v1/admin/accounts/{id}", "patch"),
        ("/api/v1/drivers/me/online", "post"),
        ("/api/v1/drivers/me/hall", "get"),
        ("/api/v1/drivers/me/locations", "post"),
        ("/api/v1/orders/{id}/arrive", "post"),
        ("/api/v1/orders/{id}/start", "post"),
        ("/api/v1/orders/{id}/end", "post"),
        ("/api/v1/orders/{id}/payments", "post"),
        ("/api/v1/payments/{id}", "get"),
        ("/api/v1/payment-notifications/{provider}", "post"),
    ]:
        assert method in spec["paths"][path]
    quote = spec["components"]["schemas"]["QuoteDTO"]["properties"]
    assert {"simulated", "historical_basis_version"} <= quote.keys()
    types = (root / "frontend/src/types/api.d.ts").read_text("utf8")
    assert '"/api/v1/quotes"' in types and '"/api/v1/admin/qualifications"' in types
    assert "historical_basis_version" in types and "QualificationReviewCommand" in types
    for path in (
        "/api/v1/drivers/me/online",
        "/api/v1/drivers/me/hall",
        "/api/v1/drivers/me/locations",
        "/api/v1/orders/{id}/arrive",
        "/api/v1/orders/{id}/start",
        "/api/v1/orders/{id}/end",
        "/api/v1/orders/{id}/payments",
        "/api/v1/payments/{id}",
        "/api/v1/payment-notifications/{provider}",
    ):
        assert f'"{path}"' in types
    assert {"billing_status", "billing_review_reason", "observation_source"} <= (
        spec["components"]["schemas"]["OrderDTO"]["properties"].keys()
    )


def login(i=1):
    r = client.post(API + "/auth/login", json={"phone": f"1990000000{i}", "password": DEMO_PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["data"]["access_token"]}


def request_body():
    with SessionLocal() as db:
        kind = db.scalar(select(VehicleType).filter_by(code="DEMO"))
        _, service = RouteService.load(db, "campus-demo-v1")
        by_name = {n.name: n for n in service.nodes.values()}

        def place(name):
            n = by_name[name]
            return dict(name=name, node_id=n.id, **n.point.model_dump(mode="json"))

        return {
            "origin": place("北门"),
            "destination": place("体育馆"),
            "vehicle_type_id": str(kind.id),
            "departure_at": (datetime.now(UTC) + timedelta(minutes=1)).isoformat(),
        }


@pytest.fixture(autouse=True)
def clear_quotes():
    yield
    with SessionLocal.begin() as db:
        db.execute(delete(RouteQuote))


def rule():
    return PricingSnapshot(
        id="1",
        vehicle_type_id="1",
        version_no=1,
        base_fare=Decimal(8),
        base_distance_km=Decimal(3),
        base_duration_min=Decimal(10),
        price_per_km=Decimal("1.8"),
        price_per_min=Decimal(".3"),
    )


@pytest.mark.parametrize(
    "distance,duration,discount,total",
    [
        ("12000", "1680", "5", "24.60"),
        ("13000", "1920", "5", "27.60"),
        ("0", "0", "0", "8.00"),
        ("3000", "600", "0", "8.00"),
        ("1", "1", "999", "0.00"),
        ("3000", "601", "0", "8.01"),
    ],
)
def test_fare_examples(distance, duration, discount, total):
    result = FareService().calculate(rule(), Decimal(distance), Decimal(duration), Decimal(discount))
    assert result.total == total


def test_total_rounded_only_once_with_display_adjustment():
    result = FareService().calculate(rule(), Decimal("3002.8"), Decimal(601), Decimal(0))
    assert result.total == "8.01"
    assert result.distance == "0.01" and result.duration == "0.01"
    assert result.rounding_adjustment == "-0.01"
    for value in (Decimal(-1), Decimal("NaN"), Decimal("Infinity")):
        with pytest.raises(ValueError):
            FareService().calculate(rule(), value, Decimal(0), Decimal(0))


def test_historical_eta_segments_expiry_missing_and_zero_distance():
    with SessionLocal() as db:
        network, routing = RouteService.load(db)
        nodes = list(routing.nodes)
        route = routing.shortest_path(network.version_tag, nodes[0], nodes[1])
        raw = network.region_json["historical"]
    basis = HistoricalBasis.model_validate(raw)
    service = EtaService(network.version_tag, basis)
    departure = datetime.now(UTC)
    eta = service.predict(route, departure, SegmentType.SERVICE)
    assert eta.method == "HISTORICAL" and eta.model_version is None
    assert eta.duration_s == route.distance_m * 1680 / 12000
    assert eta.estimated_arrival_at == departure + timedelta(seconds=eta.duration_s)
    pickup = service.predict(route, departure, SegmentType.PICKUP)
    assert pickup.segment_type == "PICKUP"
    for invalid in [
        None,
        basis.model_copy(update={"valid_until": departure - timedelta(seconds=1)}),
        basis.model_copy(update={"observed_until": departure + timedelta(days=1)}),
    ]:
        missing = EtaService(network.version_tag, invalid).predict(route, departure, SegmentType.SERVICE)
        assert missing.method == "UNAVAILABLE"
        assert missing.duration_s is None and missing.estimated_arrival_at is None
    unavailable = service.predict(route, basis.valid_until, SegmentType.SERVICE)
    assert unavailable.method == "UNAVAILABLE"
    zero = route.model_copy(update={"distance_m": 0.0, "edge_ids": [], "to_node_id": route.from_node_id})
    assert (
        EtaService(network.version_tag, None).predict(zero, departure, SegmentType.SERVICE).duration_s
        == 0
    )


def test_quote_persists_owner_versions_sources_and_snapshot():
    body = request_body()
    response = client.post(API + "/quotes", headers=login(), json=body)
    assert response.status_code == 201, response.text
    assert response.json()["trace_id"] == response.headers["X-Trace-Id"]
    quote = QuoteDTO.model_validate(response.json()["data"])
    assert quote.route.source == "SELF_DIJKSTRA" and quote.service_eta.method == "HISTORICAL"
    assert quote.fare.total == "8.00" and quote.promotion_version_id is None
    assert timedelta(seconds=115) < quote.expires_at - datetime.now(UTC) <= timedelta(seconds=120)
    with SessionLocal() as db:
        saved = db.get(RouteQuote, int(quote.quote_id))
        assert saved.source == "SELF_DIJKSTRA" and saved.eta_method == "HISTORICAL"
        assert saved.locations_json["vehicle_type_id"] == body["vehicle_type_id"]
        assert saved.locations_json["route"] == quote.route.model_dump(mode="json")
        assert saved.locations_json["eta"] == quote.service_eta.model_dump(mode="json")
        assert saved.locations_json["pricing"]["id"] == quote.pricing_rule_id
        assert saved.locations_json["historical_basis"]["source"]
        assert saved.locations_json["synthetic"] is True
        assert quote.simulated is True
        assert quote.historical_basis_version == "synthetic-observations-v1"
        assert saved.account_id == 1 and saved.departure_at.tzinfo is None
        assert saved.fare_json == quote.fare.model_dump(mode="json")
        historical = rule_catalog.pricing_version(db, quote.pricing_rule_id)
        assert (
            FareService().calculate(historical, saved.distance_m, saved.duration_s, Decimal(0))
            == quote.fare
        )


def test_quotes_require_passenger_and_reject_server_fields():
    body = request_body()
    assert client.post(API + "/quotes", json=body).status_code == 401
    for role in (2, 3):
        assert client.post(API + "/quotes", json=body, headers=login(role)).status_code == 403
    response = client.post(API + "/quotes", json=body | {"amount": "0.01"}, headers=login())
    assert response.status_code == 422
    body["departure_at"] = "2027-01-02T08:00:00"
    assert client.post(API + "/quotes", json=body, headers=login()).status_code == 422


@pytest.mark.parametrize(
    "case,expected",
    [
        ("promotion", "PROMOTION_UNAVAILABLE"),
        ("coordinate", "INVALID_COORDINATE"),
        ("node", "NODE_NOT_MATCHED"),
        ("vehicle", "VEHICLE_TYPE_UNAVAILABLE"),
        ("pricing", "PRICING_UNAVAILABLE"),
        ("outside", "INVALID_COORDINATE"),
        ("unreachable", "ROUTE_UNREACHABLE"),
    ],
)
def test_quote_failure_has_no_partial_snapshot(case, expected):
    body = request_body()
    if case == "promotion":
        body["promotion_version_id"] = "999"
    elif case == "coordinate":
        body["origin"]["coord_system"] = "WGS84"
    elif case == "node":
        body["origin"]["node_id"] = "999999"
    elif case == "vehicle":
        body["vehicle_type_id"] = "999999"
    elif case == "pricing":
        body["departure_at"] = "2025-01-01T00:00:00Z"
    elif case == "outside":
        body["origin"]["longitude"] = 120.0
    else:
        with SessionLocal() as db:
            _, route = RouteService.load(db)
            n = next(n for n in route.nodes.values() if n.name == "孤立站点")
            body["destination"] = dict(name=n.name, node_id=n.id, **n.point.model_dump(mode="json"))
    response = client.post(API + "/quotes", json=body, headers=login())
    assert response.status_code in (409, 422, 503), response.text
    assert response.json()["error"]["code"] == expected
    with SessionLocal() as db:
        assert db.scalar(select(func.count(RouteQuote.id))) == 0


def test_same_node_is_zero_route_but_keeps_base_fare():
    body = request_body()
    body["destination"] = body["origin"]
    result = client.post(API + "/quotes", headers=login(), json=body)
    assert result.status_code == 201, result.text
    quote = result.json()["data"]
    assert quote["route"]["distance_m"] == 0 and quote["route"]["edge_ids"] == []
    assert quote["service_eta"]["duration_s"] == 0 and quote["fare"]["total"] == "8.00"


def test_missing_basis_and_production_synthetic_are_not_usable_quotes(monkeypatch):
    body = request_body()
    headers = login()
    with SessionLocal.begin() as db:
        network = db.scalar(select(RoadNetwork))
        original = network.region_json
        network.region_json = original | {"historical": None}
    try:
        response = client.post(API + "/quotes", headers=headers, json=body)
        assert response.status_code == 503 and response.json()["error"]["code"] == "ETA_UNAVAILABLE"
    finally:
        with SessionLocal.begin() as db:
            db.scalar(select(RoadNetwork)).region_json = original
    monkeypatch.setattr(settings, "app_env", "production")
    response = client.post(API + "/quotes", headers=headers, json=body)
    assert response.status_code == 503 and response.json()["error"]["code"] == "ROUTE_UNAVAILABLE"


@pytest.mark.parametrize("case", ["network", "vehicle"])
def test_disabled_dependencies_do_not_leave_quotes(case):
    body = request_body()
    headers = login()
    with SessionLocal.begin() as db:
        row = (
            db.scalar(select(RoadNetwork))
            if case == "network"
            else db.get(VehicleType, int(body["vehicle_type_id"]))
        )
        row.enabled = False
    try:
        response = client.post(API + "/quotes", headers=headers, json=body)
        expected = "ROUTE_UNAVAILABLE" if case == "network" else "VEHICLE_TYPE_UNAVAILABLE"
        assert response.status_code in (422, 503)
        assert response.json()["error"]["code"] == expected
        with SessionLocal() as db:
            assert db.scalar(select(func.count(RouteQuote.id))) == 0
    finally:
        with SessionLocal.begin() as db:
            row = (
                db.scalar(select(RoadNetwork))
                if case == "network"
                else db.get(VehicleType, int(body["vehicle_type_id"]))
            )
            row.enabled = True
