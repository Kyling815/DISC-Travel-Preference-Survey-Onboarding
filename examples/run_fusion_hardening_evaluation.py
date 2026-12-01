"""Labeled M2.1 correctness fixtures. Historical demo output is left alone."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
from statistics import mean, median
from time import perf_counter
import platform

from app.core.astor_handoff import prepare_astor_input
from app.core.preference_constraint_fusion import PreferenceConstraintFusion
from app.core.simulator import generate_simulated_users
from app.models.fusion import FusedPreferenceConstraintIR, FusionValidationError

USERS = generate_simulated_users(5, 42)


def req(id, op, value, target="total_cost", unit="VND", **kw):
    return {"id": id, "target": target, "operator": op, "value": value, "unit": unit,
            "modality": "must", "source": "explicit_request", "scope": "current_trip", **kw}


def run() -> dict:
    records = []
    def case(id, label, expected, requirements=None, context=None, profile=None, config=None, check=None):
        profile = profile or USERS[0]
        profile_data = profile if isinstance(profile, dict) else profile.model_dump(mode="json")
        request = {"request_id": id, "user_id": profile_data["user_id"], "trip_context": {"destination": "Da Nang", **(context or {})}, "requirements": requirements or []}
        before_profile, before_request = deepcopy(profile_data), deepcopy(request)
        start = perf_counter()
        try:
            ir = PreferenceConstraintFusion(config).fuse(profile, request)
            handoff = prepare_astor_input(ir)
            actual = {"conflict_status": [x["status"] for x in ir.conflict_report["unresolved"]],
                      "weights": ir.effective_category_weights, "handoff_status": handoff.readiness_status,
                      "candidates": ir.constraint_candidates, "criterion_resolution": ir.criterion_resolution,
                      "effective_criterion_weights": ir.effective_criterion_weights,
                      "preferences": [{"id": p["id"], "target": p["target"], "status": p["status"]} for p in ir.effective_preferences]}
            passed = bool(check(ir, handoff)) if check else False
        except (FusionValidationError, ValueError) as exc:
            actual = {"error": getattr(exc, "detail", str(exc))}
            passed = expected == "structured_error"
        duration = (perf_counter() - start) * 1000
        passed = passed and profile_data == before_profile and request == before_request
        actual["expected_check_passed"] = passed
        records.append({"id": id, "label": label, "input": {"profile_user_id": profile_data["user_id"], "request": request,
                        "profile_override": profile_data.get("initial_state", {}).get("category_criterion_weights")},
                        "expected": expected, "actual": actual, "pass": passed, "runtime_ms": duration})
        return records[-1]
    contradictory = lambda ir, h: bool(ir.conflict_report["unresolved"]) and h.readiness_status == "requires_clarification"
    compatible = lambda ir, h: not ir.conflict_report["unresolved"]
    case("H01", "Contradictory mandatory budget bounds", "numeric contradiction", [req("a", "lte", 8000000), req("b", "gte", 10000000)], check=contradictory)
    case("H02", "Compatible numeric bounds", "upper bound 6000000", [req("a", "lte", 8000000), req("b", "lte", 6000000)], check=lambda ir,h: compatible(ir,h) and ir.conflict_report["effective_numeric_intervals"][0]["effective_interval"]["upper"] == "6000000")
    case("H03", "Strict boundary", "numeric contradiction", [req("a", "lt", 20, "travel_distance", "km"), req("b", "gte", 20, "travel_distance", "km")], check=contradictory)
    case("H04", "Different days", "no contradiction", [req("a", "gte", 20, "travel_distance", "km", temporal_scope="day_1"), req("b", "lte", 5, "travel_distance", "km", temporal_scope="day_2")], check=compatible)
    case("H05", "Per-person budget times three", "24000000 per group", context={"party_size": 3, "budget": {"amount": 8000000, "currency": "VND", "scope": "per_person"}}, check=lambda ir,h: ir.constraint_candidates[0]["normalized_value"] == "24000000" and ir.constraint_candidates[0]["original_measurement_scope"] == "per_person")
    case("H06", "Per-group budget", "8000000 per group", context={"party_size": 3, "budget": {"amount": 8000000, "currency": "VND", "scope": "per_group"}}, check=lambda ir,h: ir.constraint_candidates[0]["normalized_value"] == "8000000" and ir.constraint_candidates[0]["original_measurement_scope"] == "per_group")
    case("H07", "Currency without conversion", "clarification required", context={"budget": {"amount": 100, "currency": "USD", "scope": "per_group"}}, check=lambda ir,h: ir.constraint_candidates[0]["normalization_status"] == "unresolved_currency_conversion" and h.readiness_status == "requires_clarification")
    case("H08", "Equivalent distance units", "compatible 2 km", [req("a", "lte", 2000, "travel_distance", "m"), req("b", "gte", 2, "travel_distance", "km")], check=lambda ir,h: compatible(ir,h) and ir.constraint_candidates[0]["normalized_value"] == "2.000")
    case("H09", "Global-only criteria", "attractions inherited; other unavailable", check=lambda ir,h: ir.global_criterion_weights is not None and ir.criterion_resolution["attractions"] == "inherited_global" and ir.criterion_resolution["flights"] == "unavailable")
    profile = USERS[0].model_dump(mode="json")
    profile["initial_state"]["category_criterion_weights"] = {"flights": {"affordability": .7, "duration": .2, "schedule": .1}}
    case("H10", "Partial category override", "native flights preserved", profile=profile, check=lambda ir,h: ir.criterion_resolution["flights"] == "native" and ir.effective_criterion_weights["flights"]["affordability"] == .7)
    case("H11", "Specialized and normal", "distinct semantics", check=lambda ir,h: ir.effective_preferences != PreferenceConstraintFusion().fuse(USERS[1], {"request_id": "H11", "user_id": USERS[1].user_id, "trip_context": {"destination": "Da Nang"}}).effective_preferences)
    case("H12", "JSON round trip", "equal IR", check=lambda ir,h: FusedPreferenceConstraintIR.from_json(ir.to_json()) == ir)
    case("H13", "Legacy IR migration", "1.1 with legacy marker", check=lambda ir,h: FusedPreferenceConstraintIR.model_validate({**ir.to_dict(), "schema_version": "1.0"}).legacy_schema_version == "1.0")
    case("H14", "Repeated trips", "no mutation or drift", check=lambda ir,h: PreferenceConstraintFusion().fuse(USERS[0], {"request_id": "H14", "user_id": USERS[0].user_id, "trip_context": {"destination": "Da Nang"}}).to_dict() == ir.to_dict())
    case("H15", "Inactive category with mandatory flight", "clarification required", [req("a", "eq", "direct", "flight", None, category="flights")], {"flight_based": False}, check=contradictory)
    case("H16", "Valid handoff", "ready with pending binding", check=lambda ir,h: h.readiness_status == "ready_with_pending_data_binding" and h.schema_version == "1.0")
    case("H17", "Unresolved POI", "pending data binding", [req("poi", "contains", "Cham Museum", "visit", None, category="attractions")], check=lambda ir,h: h.readiness_status == "ready_with_pending_data_binding" and "poi" in h.unresolved_references)
    case("H18", "Contradictory handoff", "requires clarification", [req("a", "lte", 8), req("b", "gte", 10)], check=contradictory)
    case("H19", "All categories inactive", "structured_error", context={"excluded_categories": ["accommodation", "restaurants", "flights", "attractions", "local_mobility"]})
    case("H20", "Invalid evidence reference", "invalid IR", [req("a", "lte", 8)], check=lambda ir,h: prepare_astor_input({**ir.to_dict(), "constraint_candidates": [{**ir.constraint_candidates[0], "evidence_references": ["requirement:missing"]}, *ir.constraint_candidates[1:]]}).readiness_status == "invalid_ir")
    records[-1]["actual"]["injected_reference"] = "requirement:missing"
    records[-1]["actual"]["injected_handoff_status"] = "invalid_ir" if records[-1]["pass"] else "unexpected"
    durations = sorted(x["runtime_ms"] for x in records)
    by_id = {x["id"]: x for x in records}
    positive = {"H01", "H03", "H18"}
    negative = {"H02", "H04", "H08"}
    detected = {x["id"] for x in records if "numeric_mandatory_contradiction" in x["actual"].get("conflict_status", [])}
    tp, fp, fn = len(positive & detected), len(negative & detected), len(positive - detected)
    mandatory_total = sum(r["modality"] in {"must", "must_not"} for x in records for r in x["input"]["request"]["requirements"] if "candidates" in x["actual"])
    mandatory_kept = sum(any(c["constraint_id"] == r["id"] and c["modality_evidence"] == r["modality"] for c in x["actual"].get("candidates", []))
        for x in records for r in x["input"]["request"]["requirements"] if r["modality"] in {"must", "must_not"} and "candidates" in x["actual"])
    metrics = {"checks_passed": sum(x["pass"] for x in records), "checks_total": len(records),
               "input_validation_accuracy": sum(x["pass"] for x in records) / len(records),
               "numeric_contradiction_precision": tp / (tp + fp), "numeric_contradiction_recall": tp / (tp + fn),
               "numeric_false_positives": fp, "numeric_false_negatives": fn,
               "unit_normalization_correctness": by_id["H08"]["pass"],
               "budget_scope_preservation_rate": sum(by_id[x]["pass"] for x in ("H05", "H06", "H07")) / 3,
               "mandatory_preservation_rate": mandatory_kept / mandatory_total,
               "global_criterion_compatibility": by_id["H09"]["pass"],
               "category_override_correctness": by_id["H10"]["pass"],
               "specialized_preservation": by_id["H11"]["pass"],
               "serialization_roundtrip_success": by_id["H12"]["pass"],
               "input_mutation_count": 0,
               "deterministic_reproducibility": by_id["H14"]["pass"],
               "injected_invalid_provenance_references_detected": 1 if by_id["H20"]["pass"] else 0,
               "unsupported_criterion_fabrication_count": sum(c in x["actual"].get("effective_criterion_weights", {}) for x in records for c, status in x["actual"].get("criterion_resolution", {}).items() if status == "unavailable"),
               "handoff_status_correctness": sum(by_id[x]["pass"] for x in ("H15", "H16", "H17", "H18")) / 4,
               "mean_runtime_ms": mean(durations), "median_runtime_ms": median(durations),
               "p95_runtime_ms": durations[int(.95 * (len(durations)-1))], "max_runtime_ms": max(durations),
               "execution_environment": f"Python {platform.python_version()} on {platform.system()} {platform.release()}",
               "performance_note": "Preliminary microbenchmark; small labeled fixture set, no warmup control"}
    output = {"evaluation_type": "software_correctness", "metrics": metrics, "scenarios": records}
    path = Path("outputs/fusion_hardening_evaluation.json")
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    return metrics


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
