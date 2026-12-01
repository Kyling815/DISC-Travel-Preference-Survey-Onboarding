# M2.1 Fusion Hardening

## Baseline and scope

The repository retains the original DISC questionnaire, `UserProfile`, `PTSOnboardingProfile`, and five synthetic users. Before M2.1, 33 tests passed and the existing 10-case fusion demo passed 8 checks. M2.1 adds deterministic scalar numeric reasoning, measurement-aware budget handling, a hierarchical criterion interface, IR validation, generated invariant tests, and an ASTOR handoff. It does not implement formal ASTOR classification, data binding, or optimization.

```mermaid
flowchart TD
    A[DISC profile: global or native criteria] --> B[Profile adapter]
    C[Structured trip request] --> D[Schema and unit validation]
    B --> E[Context applicability and criterion resolution]
    D --> F[Original and normalized measurements]
    E --> G[Preference and numeric conflict fusion]
    F --> G
    G --> H[Fused IR 1.1]
    H --> I[ASTOR handoff validation]
    I --> J[Future ASTOR formalization]
```

## M2.1.1 Numeric semantics

Supported scalar operators are `gte`, `gt`, `lte`, `lt`, `eq`, and `neq`; `contains` is retained for nonnumeric requirements. Inclusive and strict endpoints are distinct. `neq` contributes to an excluded-value set, so `x == 20` and `x != 20` contradict, while `x >= 20` and `x != 20` do not. The detector intersects bounds only within the exact identity `(target, category, entity_reference, aggregation_scope, temporal_scope, normalized_unit, normalized_measurement_scope, period, rating_scale)`. Unknown identity or unresolved normalization is kept as pending validation. The exact `total_cost` target has a documented ontology meaning of group total per trip when no measurement scope or period is supplied; the original missing fields and inserted default evidence remain visible. Other monetary targets receive no such default. A multiple-requirement contradiction retains all contributing IDs. A tighter compatible bound is reported as an effective interval; original candidates remain intact. Mandatory versus soft incompatibility is a potential trade-off, never a hard relaxation. Soft versus soft remains available downstream. This is scalar interval reasoning, not general satisfiability.

Example: `total_cost <= 8,000,000 VND` and `total_cost >= 10,000,000 VND`, with matching scope, produce `numeric_mandatory_contradiction`, preserve both candidates, and block handoff.

## M2.1.2 Measurements and budgets

The registry normalizes metres to kilometres and minutes/hours to seconds. Count targets require integers. Rating constraints require an explicit rating scale; different scales are not compared. VND amounts require integer precision. Other currencies require an uppercase three-letter code and remain unresolved without an explicitly configured rate and provenance. An exchange rate is never inferred.

A budget records `amount`, `currency`, `scope` (`per_person`, `per_group`, legacy `total`), and `period`. `TripContext.party_size` is optional: missing party size cannot be interpreted as one traveler. A uniform per-person cap with known party size yields an aggregate comparison value, while `original_value` and `original_measurement_scope` retain individual semantics. For example, VND 8,000,000 per person and party size 3 yields VND 24,000,000 per group per trip. Group caps are retained. Context budget is a separate `CTX_BUDGET` candidate so an explicit contradictory requirement remains visible and comparable when measurement scope and period match. Inclusive calendar dates are checked against `duration_days` only when both dates are supplied; no universal days-to-nights rule is imposed.

## M2.1.3 Criterion resolution

Existing onboarding emits one global five-dimensional criterion vector. M2.1 retains it as `global_criterion_weights`. It projects that vector only to `attractions`, where all five original criterion names have the existing attraction scoring interpretation. It does not blindly copy it to accommodation, restaurants, flights, or mobility. Those categories are `unavailable` until a native category vector or explicit trip override is supplied. Native category vectors are read from `category_criterion_weights` or the older nested `criterion_weights` form. `FusionConfig.category_criterion_overrides` supplies full explicit trip vectors; `criterion_multipliers` adjusts available dimensions only. Each category reports `native`, `explicit_override`, `inherited_global`, or `unavailable`. No scoring engine is added. A future scorer can evaluate `w'_c * sum(theta'_{c,j} * phi_{c,j}(a))` only where both criterion weights and matching feature definitions are available; semantic preferences remain separate.

## M2.1.4 IR stability

`FusedPreferenceConstraintIR` is version 1.1. `to_json`/`from_json` round-trip semantically. A 1.0 JSON record is accepted through a migration adapter, marked `legacy_schema_version=1.0`, and its category criterion vectors are labeled `legacy_unverified`; their provenance is not invented. Unknown versions, duplicate IDs, invalid modality/status, nonfinite or unnormalized weights, and missing evidence fail validation. Optional extension fields are preserved by Pydantic `extra=allow`; callers must not use them as formal semantics without an explicit contract. Runtime metadata is outside the IR.

## M2.1.5 Testing

`tests/test_fusion_hardening.py` contains independent labeled numeric/budget/criterion/handoff expectations and seeded generated interval and fusion invariants. The 250 interval cases verify commutativity, strict boundaries, redundancy, and tightening. The 100 generated fusion cases verify compatible bounds, deterministic output, mandatory preservation, and immutability. A further 100 generated category vectors verify exclusion renormalization and non-negativity. This is seeded property-style testing without an additional Hypothesis dependency. Tests also exercise legacy loading, invalid schema fields, dangling evidence, and duplicate semantic objectives. No original DISC test was removed.

## M2.1.6 Handoff

See [ASTOR_HANDOFF_CONTRACT.md](ASTOR_HANDOFF_CONTRACT.md). The adapter validates an IR and returns a data-only handoff with readiness state. It does not build a formal AST or assign priority tiers.

Run from the repository root:

```powershell
py -m pytest -q
py -m examples.run_fusion_demo
py -m examples.run_fusion_hardening_evaluation
```

The new evaluator writes `outputs/fusion_hardening_evaluation.json`; the ten original scenarios remain in the existing demo. These results are software correctness fixtures and preliminary runtime microbenchmarks, not evidence about itinerary quality or user satisfaction.

## Limits

The target registry is deliberately small. Unknown numeric semantics remain pending, not silently compared. Currency rates require supplied provenance. Group aggregate normalization retains but does not enforce every individual's cap. Entity names are not resolved to IDs. Nonlinear, cross-variable, and candidate-dependent feasibility remain for downstream modules. Legacy 1.0 criterion provenance cannot be reconstructed reliably.
