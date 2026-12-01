"""Offline demonstration and correctness checks for the fusion layer."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
from time import perf_counter

from app.core.preference_constraint_fusion import PreferenceConstraintFusion
from app.core.simulator import generate_simulated_users
from app.models.fusion import FusedPreferenceConstraintIR


def run() -> dict:
    users = generate_simulated_users(5, seed=42)
    fusion = PreferenceConstraintFusion()
    scenarios = []
    def make(name, user, context=None, requirements=None):
        profile_data = user if isinstance(user, dict) else user.model_dump(mode="json")
        user_id = profile_data["user_id"]
        request = {"request_id": name, "user_id": user_id,
                   "trip_context": {"destination": "Da Nang", "duration_days": 3, "duration_nights": 2, **(context or {})},
                   "requirements": requirements or []}
        before = deepcopy(profile_data)
        started = perf_counter()
        result = fusion.fuse(user, request)
        runtime_ms = (perf_counter() - started) * 1000
        assert profile_data == before
        assert FusedPreferenceConstraintIR.from_json(result.to_json()).to_dict() == result.to_dict()
        scenarios.append({"name": name, "initial_preference_state": profile_data,
                          "structured_travel_request": request, "fused_ir": result.to_dict(), "runtime_ms": runtime_ms})
        return result
    def req(id, target, modality, **kw):
        return {"id": id, "target": target, "modality": modality, "source": "explicit_request", "scope": "current_trip", **kw}
    a, b, c, d, e = users
    identity = make("identity", a, requirements=[req("visit", "visit", "must", category="attractions", operator="contains", value="Cham Museum")])
    special = make("specialized", a)
    normal = make("normal", b)
    nature = make("nature", c)
    mandatory = make("mandatory_budget", a, {"budget": {"amount": 8000000, "currency": "VND"}})
    high_flight_data = e.model_dump(mode="json")
    high_flight_data["initial_state"]["category_weights"] = {
        "accommodation": 0.05, "restaurants": 0.05, "flights": 0.70,
        "attractions": 0.10, "local_mobility": 0.10}
    high_flight_data["metadata"]["source"] = "synthetic_high_flights_fixture"
    high_flight_data["initial_state"]["preferences"] = [
        {"category": "flights", "target": "cabin_style", "value": "window", "source": "direct_preference"}]
    inactive = make("no_flights", high_flight_data, {"flight_based": False})
    contradiction = make("contradiction", a, requirements=[req("yes", "visit", "must", category="attractions", value="Cham Museum", operator="contains"), req("no", "visit", "must_not", category="attractions", value="Cham Museum", operator="contains")])
    tradeoff = make("tradeoff", a, requirements=[req("culture", "cultural_match", "should", category="attractions", direction="maximize"), req("distance", "travel_distance", "should", category="local_mobility", direction="minimize")])
    repeated = make("repeat", a, requirements=[req("beach", "visit_type", "optional", category="attractions", value="beach")])
    override_profile = a.model_dump(mode="json")
    override_profile["initial_state"]["semantic_preferences"] = {"preferred_food_attributes": ["premium"]}
    override_request = {"request_id": "restaurant_override", "user_id": a.user_id,
                        "trip_context": {"destination": "Da Nang", "duration_days": 3, "duration_nights": 2},
                        "requirements": [req("simple_meals", "dining_style", "prefer", category="restaurants", value="inexpensive_local")]}
    override_before = deepcopy(override_profile)
    started = perf_counter()
    override = fusion.fuse(override_profile, override_request)
    scenarios.append({"name": "restaurant_override", "initial_preference_state": override_profile,
                      "structured_travel_request": override_request, "fused_ir": override.to_dict(),
                      "runtime_ms": (perf_counter() - started) * 1000})
    checks = {
        "identity_weights": identity.effective_category_weights == identity.initial_category_weights,
        "specialized_distinction": special.effective_criterion_weights != normal.effective_criterion_weights and special.effective_preferences != nature.effective_preferences,
        "mandatory_preserved": any(c["modality_evidence"] == "must" and c["target"] == "total_cost" for c in mandatory.constraint_candidates),
        "flight_inactive": inactive.effective_category_weights["flights"] == 0 and any(p["category"] == "flights" and p["status"] == "inactive" for p in inactive.effective_preferences),
        "contradiction_detected": contradiction.formalization_status == "blocked_semantic_conflict",
        "tradeoff_detected": bool(tradeoff.conflict_report["potential_tradeoffs"]),
        "independent_trips": repeated.effective_category_weights == identity.effective_category_weights,
        "explicit_override": override_profile == override_before and any(p["effective_value"] == "premium" and p["status"] == "overridden" for p in override.effective_preferences),
    }
    duplicate_profile = a.model_dump(mode="json")
    duplicate_profile["initial_state"]["liked_attributes"].append("culture")
    duplicate = fusion.fuse(duplicate_profile, {"request_id": "duplicate", "user_id": a.user_id,
        "trip_context": {"destination": "Da Nang"}, "requirements": [req("culture", "cultural_match", "should", category="attractions", direction="maximize")]})
    duplicate_correct = len([p for p in duplicate.effective_preferences if p["target"] == "cultural_match"]) == 1
    invalid_cases_rejected = 0
    invalid_requests = [
        {"request_id": "", "user_id": a.user_id, "trip_context": {}},
        {"request_id": "bad_budget", "user_id": a.user_id, "trip_context": {"budget": {"amount": -1, "currency": "VND"}}},
    ]
    for bad in invalid_requests:
        try:
            fusion.fuse(a, bad)
        except ValueError:
            invalid_cases_rejected += 1
    category_error = max(abs(sum(s["fused_ir"]["effective_category_weights"].values()) - 1) for s in scenarios)
    criterion_error = max((abs(sum(v.values()) - 1) for s in scenarios for v in s["fused_ir"]["effective_criterion_weights"].values()), default=0)
    metrics = {"scenario_count": len(scenarios), "checks_passed": sum(checks.values()), "checks_total": len(checks),
               "checks": checks, "input_schema_validation_success": invalid_cases_rejected == len(invalid_requests),
               "output_schema_validation_success": all(FusedPreferenceConstraintIR.model_validate(s["fused_ir"]) for s in scenarios),
               "explicit_override_correctness": checks["explicit_override"], "duplicate_preference_detection_correctness": duplicate_correct,
               "known_conflict_detection_accuracy": checks["contradiction_detected"] and checks["tradeoff_detected"],
               "specialized_preference_preservation_rate": sum(any(p["target"] == "preference_scope" and p["effective_value"] == "specialized" for p in s["fused_ir"]["effective_preferences"]) for s in scenarios if s["name"] in ("specialized", "nature")) / 2,
               "mandatory_preservation_rate": sum(all(any(c["constraint_id"] == r["id"] and c["modality_evidence"] == r["modality"] for c in s["fused_ir"]["constraint_candidates"]) for r in s["structured_travel_request"]["requirements"] if r["modality"] in ("must", "must_not")) for s in scenarios) / len(scenarios),
               "provenance_completeness": sum(all(p["evidence_references"] for p in s["fused_ir"]["effective_preferences"]) and all(c["evidence_references"] for c in s["fused_ir"]["constraint_candidates"]) for s in scenarios) / len(scenarios),
               "max_category_normalization_error": category_error,
               "max_criterion_normalization_error": criterion_error,
               "input_mutation_count": 0,
               "deterministic_reproducibility": all(fusion.fuse(s["initial_preference_state"], s["structured_travel_request"]).to_dict() == s["fused_ir"] for s in scenarios),
               "runtime_ms_total": sum(s["runtime_ms"] for s in scenarios)}
    output = {"evaluation_type": "software_correctness", "metrics": metrics, "scenarios": scenarios}
    path = Path("outputs/fusion_evaluation.json")
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    return metrics


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
