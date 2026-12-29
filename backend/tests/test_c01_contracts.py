"""Consumer examples and invalid inputs must agree with C01 Pydantic contracts."""

import copy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.modules.admin.schemas import (
    AppendTicketEventRequest,
    PromotionSnapshot,
    QualificationReviewCommand,
    QualificationReviewDTO,
    ResolveTicketRequest,
    TicketDTO,
)
from app.modules.driver.contract_bundle import CONTRACTS
from app.modules.driver.schemas import (
    DriverProfileDTO,
    OnlineRequest,
    OnlineStatusDTO,
    QualificationSubmissionDTO,
    SubmitMaterialsRequest,
)

FIXTURES = Path(__file__).resolve().parents[2] / "docs/api/c01/fixtures"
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
    "body",
    [
        {"material_type": "VEHICLE", "file_id": "4003"},
        {
            "material_type": "DRIVING",
            "file_id": "4002",
            "vehicle": {"plate_no": "津A·TEST1", "vehicle_type_id": "1"},
        },
        {"material_type": "LICENSE", "file_id": "4002"},
        {"material_type": "DRIVING", "file_id": 4002},
        {
            "material_type": "VEHICLE",
            "file_id": "4003",
            "vehicle": {"plate_no": "", "vehicle_type_id": "1"},
        },
    ],
)
def test_submit_materials_shape(body):
    with pytest.raises(ValidationError):
        SubmitMaterialsRequest.model_validate(body)


@pytest.mark.parametrize(
    "change",
    [
        {"status": "PENDING", "reviewer_id": "1"},
        {"status": "APPROVED", "reviewed_at": None},
        {"status": "REJECTED", "opinion": None},
        {"status": "REJECTED", "opinion": "   "},
        {"material_type": "VEHICLE", "vehicle_id": None},
        {"version_no": 0},
        {"version_no": True},
    ],
)
def test_submission_review_consistency(change):
    body = read("submission-approved.json")
    body.update(change)
    with pytest.raises(ValidationError):
        QualificationSubmissionDTO.model_validate(body)


@pytest.mark.parametrize(
    "body",
    [
        {"submission_id": "501", "version_no": 1, "decision": "REJECTED"},
        {"submission_id": "501", "version_no": 1, "decision": "REJECTED", "opinion": "  "},
        {"submission_id": "501", "version_no": 0, "decision": "APPROVED"},
        {"submission_id": 501, "version_no": 1, "decision": "APPROVED"},
        {"submission_id": "501", "version_no": 1, "decision": "PASS"},
        {"submission_id": "501", "version_no": 1, "decision": "APPROVED", "force": True},
    ],
)
def test_review_command_requires_version_and_reject_reason(body):
    with pytest.raises(ValidationError):
        QualificationReviewCommand.model_validate(body)


def test_review_result_refreshes_aggregate_status():
    result = QualificationReviewDTO.model_validate(read("review-result-approved.json"))
    assert result.submission.status == "APPROVED"
    assert result.driver_qualification_status == "APPROVED"
    pending = read("submission-pending.json")
    with pytest.raises(ValidationError):
        QualificationReviewDTO.model_validate(
            {
                "submission": pending,
                "driver_qualification_status": "PENDING",
                "vehicle_approval_status": None,
            }
        )


@pytest.mark.parametrize(
    "body",
    [
        {"online": True, "vehicle_id": None},
        {"online": True},
        {"online": False, "vehicle_id": "8"},
    ],
)
def test_online_switch_binds_vehicle_only_when_going_online(body):
    with pytest.raises(ValidationError):
        OnlineRequest.model_validate(body)


@pytest.mark.parametrize(
    "change",
    [
        {"online": True, "online_at": None},
        {"online": True, "active_vehicle_id": None},
        {"online": False, "online_at": "2027-01-02T08:30:00+08:00"},
        {"online": False, "eligible_until": "2027-01-02T10:30:00+08:00"},
    ],
)
def test_online_status_shift_fields(change):
    body = copy.deepcopy(read("online-status.json"))
    body.update(change)
    with pytest.raises(ValidationError):
        OnlineStatusDTO.model_validate(body)


@pytest.mark.parametrize(
    "change",
    [
        {"coord_system": "WGS-84"},
        {"collected_at": "2027-01-02T08:30:05"},
        {"source": "SIM"},
        {"longitude": 190.0},
        {"latitude": 39.0901, "extra": "x"},
    ],
)
def test_location_upload_rejects_bad_sample(change):
    body = read("location-upload.json")
    body.update(change)
    with pytest.raises(ValidationError):
        from app.modules.driver.schemas import LocationUploadRequest

        LocationUploadRequest.model_validate(body)


@pytest.mark.parametrize(
    "change",
    [
        {"online": True, "active_vehicle_id": None},
        {"active_vehicle_id": "9"},
        {"qualification_status": "APPROVED", "review_summary": []},
        {
            "review_summary": [
                {
                    "material_type": "DRIVING",
                    "version_no": 1,
                    "status": "PENDING",
                    "opinion": None,
                    "reviewed_at": None,
                },
                {
                    "material_type": "DRIVING",
                    "version_no": 2,
                    "status": "PENDING",
                    "opinion": None,
                    "reviewed_at": None,
                },
            ]
        },
    ],
)
def test_driver_profile_summary_consistency(change):
    body = copy.deepcopy(read("driver-profile.json"))
    body.update(change)
    with pytest.raises(ValidationError):
        DriverProfileDTO.model_validate(body)


@pytest.mark.parametrize(
    "change",
    [
        {"status": "OPEN", "result": "已处理"},
        {"status": "RESOLVED", "result": None},
        {"status": "RESOLVED", "result": "  "},
        {"status": "PROCESSING", "handler_id": None},
        {
            "events": [
                {
                    "id": "7001",
                    "ticket_id": "999",
                    "actor_id": "5",
                    "event_type": "CREATED",
                    "content": "x",
                    "file_id": None,
                    "created_at": "2027-01-02T10:00:00+08:00",
                }
            ]
        },
    ],
)
def test_ticket_states_stay_consistent(change):
    body = copy.deepcopy(read("ticket-resolved.json"))
    body.update(change)
    with pytest.raises(ValidationError):
        TicketDTO.model_validate(body)


@pytest.mark.parametrize(
    "body",
    [
        {"event_type": "CREATED", "content": "伪造创建事件"},
        {"event_type": "RESOLVED", "content": "伪造处置事件"},
        {"event_type": "EVIDENCE", "content": ""},
        {"event_type": "EVIDENCE", "content": "证据", "actor_id": "5"},
    ],
)
def test_ticket_event_append_rules(body):
    with pytest.raises(ValidationError):
        AppendTicketEventRequest.model_validate(body)


@pytest.mark.parametrize(
    "body",
    [
        {"decision": "RESOLVED", "reason": "已处理", "expected_status": "RESOLVED"},
        {"decision": "RESOLVED", "reason": "", "expected_status": "OPEN"},
        {"decision": "CLOSED", "reason": "已处理", "expected_status": "OPEN"},
    ],
)
def test_ticket_resolution_requires_open_expected_status(body):
    with pytest.raises(ValidationError):
        ResolveTicketRequest.model_validate(body)


@pytest.mark.parametrize(
    "change",
    [
        {"valid_until": "2026-12-31T00:00:00+08:00"},
        {"discount_amount": "0.00"},
        {"min_fare": 20.0},
        {"per_user_limit": 0},
    ],
)
def test_promotion_snapshot_values(change):
    body = read("promotion-version.json")
    body.update(change)
    with pytest.raises(ValidationError):
        PromotionSnapshot.model_validate(body)


def test_submit_review_query_share_one_version():
    pending = read("submission-pending.json")
    approve = read("review-approve.json")
    approved = read("submission-approved.json")
    review = read("review-result-approved.json")
    profile = read("driver-profile.json")
    assert pending["id"] == approve["submission_id"] == approved["id"] == review["submission"]["id"]
    assert pending["version_no"] == approve["version_no"] == approved["version_no"]
    assert approved["status"] == approve["decision"] == review["submission"]["status"]
    assert approved["opinion"] == approve["opinion"]
    driving = next(s for s in profile["review_summary"] if s["material_type"] == "DRIVING")
    assert driving["status"] == "APPROVED"
    assert driving["opinion"] == approve["opinion"]
    assert profile["qualification_status"] == review["driver_qualification_status"]


def test_ticket_chain_keeps_original_content_and_evidence():
    created = read("ticket-open.json")
    processing = read("ticket-processing.json")
    appended = read("ticket-event.json")
    resolve = read("ticket-resolve.json")
    resolved = read("ticket-resolved.json")
    assert created["id"] == processing["id"] == resolved["id"]
    assert created["content"] == processing["content"] == resolved["content"]
    assert created["events"][0]["content"] == created["content"]
    assert processing["status"] == resolve["expected_status"] == "PROCESSING"
    assert processing["handler_id"] == resolved["handler_id"]
    assert resolved["result"] == resolve["reason"]
    evidence = resolved["events"][1]
    assert evidence["event_type"] == appended["event_type"] == "EVIDENCE"
    assert evidence["content"] == appended["content"]
    assert set(created["evidence_file_ids"]) | {appended["file_id"]} == set(
        resolved["evidence_file_ids"]
    )
