"""Order classification for history, driver earnings and dispatch workload."""

from sqlalchemy import select

from app.modules.intelligent.models import CityScenario, DemoJourney, RouteQuote

from .models import RideOrder


def simulated_order_ids():
    scenario_orders = (
        select(RideOrder.id)
        .join(RouteQuote, RouteQuote.id == RideOrder.quote_id)
        .where(RouteQuote.network_id.in_(select(CityScenario.network_id)))
    )
    return scenario_orders.union_all(
        select(DemoJourney.order_id).where(DemoJourney.scenario_id.is_(None))
    )
