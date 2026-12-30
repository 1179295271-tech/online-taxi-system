"""Consumer examples and invalid inputs must agree with D01 Pydantic contracts."""

import copy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.modules.intelligent.dataset import TrajectorySample
from app.modules.intelligent.schemas import DispatchResult, EtaDTO, RouteDTO
from app.modules.order.contract_bundle import CONTRACTS
from app.modules.order.schemas import (
    CreateOrderRequest,
    FareDTO,
    OrderCommand,
    OrderDTO,
    PaymentDTO,
    QuoteRequest,
)

FIXTURES = Path(__file__).resolve().parents[2] / "docs/api/d01/fixtures"
MANIFEST = json.loads((FIXTURES / "manifest.json").read_text("utf8"))


def read(name):
    return json.loads((FIXTURES / name).read_text("utf8"))


@pytest.mark.parametrize("sample", MANIFEST, ids=lambda s: s["file"])
def test_consumer_fixture_round_trip(sample):
    value = read(sample["file"])
    model = CONTRACTS[sample["model"]]
    validated = model.model_validate(value)
    assert model.model_validate_json(validated.model_dump_json()) == validated


@pytest.mark.parametrize(
    "field,value",
    [
        ("vehicle_type_id", 1),
        ("vehicle_type_id", "0"),
        ("vehicle_type_id", "01"),
        ("departure_at", "2027-01-02T08:00:00"),
        ("passenger_id", "99"),
        ("estimated_fare", "0.01"),
    ],
)
def test_quote_request_rejects_invalid_or_server_owned_fields(field, value):
    body = read("quote-request.json")
    body[field] = value
    with pytest.raises(ValidationError):
        QuoteRequest.model_validate(body)


@pytest.mark.parametrize(
    "body",
    [
        {"quote_id": "1", "type": "RESERVATION"},
        {"quote_id": "1", "type": "IMMEDIATE", "appointment_at": "2027-01-02T10:00:00+08:00"},
        {"quote_id": "1", "type": "RESERVATION", "appointment_at": "2027-01-02T10:00:00"},
        {"quote_id": "1", "type": "IMMEDIATE", "amount": "0.00"},
    ],
)
def test_order_creation_rejects_ambiguous_times_and_client_amount(body):
    with pytest.raises(ValidationError):
        CreateOrderRequest.model_validate(body)


@pytest.mark.parametrize(
    "body",
    [
        {"expected_version": -1},
        {"expected_version": True},
        {"expected_version": "1"},
        {"expected_version": 1, "actual_distance_m": 0},
    ],
)
def test_commands_only_accept_version_not_client_observation(body):
    with pytest.raises(ValidationError):
        OrderCommand.model_validate(body)


@pytest.mark.parametrize(
    "change",
    [
        {"total": "24.61"},
        {"base": 8.0},
        {"discount": "-1.00"},
        {"total": "24.6"},
    ],
)
def test_fare_precision_and_displayed_sum(change):
    fare = read("quote-success.json")["data"]["fare"]
    fare.update(change)
    with pytest.raises(ValidationError):
        FareDTO.model_validate(fare)


def test_negative_fare_difference_is_valid():
    order = read("order-completed.json")["data"]
    order.update(actual_fare="20.00", fare_difference="-4.60")
    order["fare_detail"].update(distance="12.00", duration="5.00", total="20.00")
    assert OrderDTO.model_validate(order).fare_difference == "-4.60"


def test_unknown_actual_values_remain_null():
    order = OrderDTO.model_validate(read("order-dispatching.json")["data"])
    assert order.actual_fare is None
    assert order.actual_distance_m is None
    assert order.pickup_eta is None
    assert order.payment_status is None


def test_completed_order_cannot_claim_unconfirmed_payment():
    order = read("order-completed.json")["data"]
    order["payment_status"] = "UNKNOWN"
    with pytest.raises(ValidationError):
        OrderDTO.model_validate(order)


def test_unknown_fare_has_no_fabricated_difference():
    order = read("order-dispatching.json")["data"]
    order["fare_difference"] = "0.00"
    with pytest.raises(ValidationError):
        OrderDTO.model_validate(order)


def test_segmented_eta_example():
    order = OrderDTO.model_validate(read("order-accepted.json")["data"])
    assert order.pickup_eta.duration_s == 360
    assert order.service_eta.duration_s == 1680
    assert order.pickup_eta.estimated_arrival_at.minute == 6
    assert order.service_eta.estimated_arrival_at.minute == 34


@pytest.mark.parametrize(
    "method,duration,arrival,version",
    [
        ("UNAVAILABLE", 0, None, None),
        ("UNAVAILABLE", None, None, "rf-v1"),
        ("RF", 360, "2027-01-02T08:06:00+08:00", None),
        ("HISTORICAL", 360, "2027-01-02T08:06:00+08:00", "rf-v1"),
        ("HISTORICAL", -1, "2027-01-02T08:06:00+08:00", None),
    ],
)
def test_eta_requires_honest_prediction_basis(method, duration, arrival, version):
    body = read("eta-unavailable.json")
    body.update(method=method, duration_s=duration, estimated_arrival_at=arrival, model_version=version)
    with pytest.raises(ValidationError):
        EtaDTO.model_validate(body)


def test_zero_distance_route_is_allowed():
    route = read("quote-success.json")["data"]["route"]
    route.update(to_node_id=route["from_node_id"], edge_ids=[], distance_m=0, polyline=[])
    assert RouteDTO.model_validate(route).distance_m == 0


def test_dispatch_does_not_match_same_driver_or_order_twice():
    body = read("dispatch-result.json")
    pair = copy.deepcopy(body["matches"][0])
    pair["order_id"] = "20003"
    body["matches"].append(pair)
    with pytest.raises(ValidationError):
        DispatchResult.model_validate(body)
    body = read("dispatch-result.json")
    body["unmatched"][0]["order_id"] = "20001"
    with pytest.raises(ValidationError):
        DispatchResult.model_validate(body)


def test_dataset_uses_observed_business_time():
    sample = read("trajectory-sample.json")
    sample["actual_duration_s"] = 10
    with pytest.raises(ValidationError):
        TrajectorySample.model_validate(sample)


def test_payment_unknown_is_not_confirmed():
    payment = read("payment-unknown.json")["data"]
    payment["confirmed_at"] = "2027-01-02T08:41:00+08:00"
    with pytest.raises(ValidationError):
        PaymentDTO.model_validate(payment)


def test_export_does_not_register_unimplemented_routes():
    from app.main import app

    paths = app.openapi()["paths"]
    assert "post" in paths["/api/v1/quotes"]
    assert "post" in paths["/api/v1/orders"]  # D03 now implements order commands.
    assert "post" in paths["/api/v1/orders/{id}/start"]  # D04 now implements trip commands.
    assert "post" in paths["/api/v1/orders/{id}/payments"]  # D05 payment flow.
    bundle = json.loads((FIXTURES.parent / "contracts.openapi.json").read_text("utf8"))
    assert bundle["paths"] == {}
    for name in CONTRACTS:
        assert name in bundle["components"]["schemas"]


def test_all_local_schema_references_resolve():
    bundle = json.loads((FIXTURES.parent / "contracts.openapi.json").read_text("utf8"))

    def walk(value):
        if isinstance(value, dict):
            for key, child in value.items():
                if key == "$ref":
                    node = bundle
                    for part in child.removeprefix("#/").split("/"):
                        node = node[part]
                else:
                    walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    walk(bundle)


@pytest.mark.parametrize(
    "change",
    [
        {"driver": None},
        {"actual_distance_m": None},
        {"ended_at": "2027-01-02T08:00:00+08:00"},
        {"fare_difference": "0.00"},
        {"appointment_at": "2027-01-02T10:00:00+08:00"},
    ],
)
def test_order_details_cannot_contradict_its_lifecycle(change):
    order = read("order-completed.json")["data"]
    order.update(change)
    with pytest.raises(ValidationError):
        OrderDTO.model_validate(order)


def test_internal_eligibility_requires_vehicle_and_explanation():
    from app.modules.order.ports import DriverEligibility, EligibilityRequest

    with pytest.raises(ValidationError):
        DriverEligibility(driver_id="7", vehicle_id=None, eligible=True, reason_codes=[])
    with pytest.raises(ValidationError):
        DriverEligibility(driver_id="7", vehicle_id="8", eligible=False, reason_codes=[])
    with pytest.raises(ValidationError):
        EligibilityRequest(
            driver_id="7",
            vehicle_type_id="1",
            interval_start="2027-01-02T09:00:00+08:00",
            interval_end="2027-01-02T08:00:00+08:00",
        )
