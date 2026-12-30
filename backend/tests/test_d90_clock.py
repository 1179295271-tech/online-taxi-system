"""AC-14 exact example: service ETA is anchored at boarding, not at pickup dispatch."""

from datetime import UTC, datetime, timedelta

from app.modules.intelligent.eta import EtaService, HistoricalBasis
from app.modules.intelligent.schemas import RouteDTO, SegmentType


def test_six_minute_pickup_and_twenty_eight_minute_service(monkeypatch):
    from app.core.config import settings
    from app.modules.intelligent import eta

    start = datetime(2027, 1, 13, 0, tzinfo=UTC)  # 08:00 China Standard Time

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return start if tz else start.replace(tzinfo=None)

    monkeypatch.setattr(eta, "datetime", Clock)
    monkeypatch.setattr(settings, "eta_model_manifest", None)
    service = EtaService(
        "clock-fixture",
        HistoricalBasis(
            version="observed-clock-fixture",
            source="explicit educational test observations",
            synthetic=True,
            sample_count=10,
            observed_until=start - timedelta(days=1),
            valid_until=start + timedelta(days=1),
            distance_m="12000",
            duration_s="1680",
        ),
    )

    def route(distance):
        return RouteDTO(
            source="SELF_DIJKSTRA",
            network_version="clock-fixture",
            from_node_id="1",
            to_node_id="2",
            edge_ids=[],
            polyline=[],
            distance_m=float(distance),
        )

    pickup = service.predict(route(18000 / 7), start, SegmentType.PICKUP)
    assert pickup.duration_s == 360 and pickup.method == "HISTORICAL"
    boarding = pickup.estimated_arrival_at
    arrival = service.predict(route(12000), boarding, SegmentType.SERVICE)
    assert boarding == start + timedelta(minutes=6)
    assert arrival.duration_s == 1680 and arrival.model_version is None
    assert arrival.estimated_arrival_at == start + timedelta(minutes=34)
    assert arrival.estimated_arrival_at != start + timedelta(minutes=40)
