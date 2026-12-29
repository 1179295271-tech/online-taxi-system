"""Shared quote/settlement calculation. Inputs are service metres and seconds only."""

from decimal import ROUND_HALF_UP, Decimal, localcontext

from .ports import PricingSnapshot
from .schemas import FareDTO

CENT = Decimal("0.01")


class FareService:
    def calculate(
        self, rule: PricingSnapshot, distance_m: Decimal, duration_s: Decimal, discount: Decimal
    ) -> FareDTO:
        values = (distance_m, duration_s, discount)
        if any(not v.is_finite() or v < 0 for v in values):
            raise ValueError("Distance, duration and discount must be finite and nonnegative")
        with localcontext() as ctx:
            ctx.prec = 40
            distance = max(Decimal(0), distance_m / 1000 - rule.base_distance_km) * rule.price_per_km
            duration = max(Decimal(0), duration_s / 60 - rule.base_duration_min) * rule.price_per_min
            total = max(Decimal(0), rule.base_fare + distance + duration - discount).quantize(
                CENT, rounding=ROUND_HALF_UP
            )
            displayed = [
                v.quantize(CENT, rounding=ROUND_HALF_UP)
                for v in (rule.base_fare, distance, duration, discount)
            ]
            subtotal = max(Decimal(0), sum(displayed[:3]) - displayed[3])
            return FareDTO(
                base=f"{displayed[0]:.2f}",
                distance=f"{displayed[1]:.2f}",
                duration=f"{displayed[2]:.2f}",
                discount=f"{displayed[3]:.2f}",
                rounding_adjustment=f"{total - subtotal:.2f}",
                total=f"{total:.2f}",
            )
