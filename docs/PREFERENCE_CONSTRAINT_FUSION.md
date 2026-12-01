# Preference–Constraint Fusion Layer

## Purpose and boundary

The existing onboarding code estimates long-term preferences. This layer combines those estimates with a validated, structured trip request. It produces evidence for later ASTOR formalization. It does not classify Hard/Strong Soft/Weak Soft constraints, bind data, check itinerary feasibility, or call an LLM.

```mermaid
flowchart TD
  A[UserProfile or PTSOnboardingProfile] --> C[Profile adapter]
  B[StructuredTravelRequest JSON or Python object] --> D[Request validation]
  C --> E[Context applicability and weights]
  D --> E
  E --> F[Preference merging and conflict detection]
  F --> G[FusedPreferenceConstraintIR v1.1]
  G --> H[Future ASTOR module]
```

## Existing DISC integration

`app/core/initial_state.py` emits `UserProfile` with category weights, one five-dimensional criterion vector, themes, likes/dislikes, and activity preferences. `app/core/onboarding.py` emits `PTSOnboardingProfile`, also with one five-dimensional criterion vector, semantic preferences, trip constraints, DISC scores, confidence, and provenance. The five categories and criterion names are defined in `app/models/schemas.py`. The legacy simulator has five archetypes, including a same-category-weight specialized/general pair and different specialties. Existing persisted output uses JSON; no database is involved. The fusion adapter accepts either profile model or equivalent dict and retains available DISC/provenance metadata. The global criterion vector is retained separately and projected only to attractions, where the existing criterion semantics are documented. An absent vector is explicitly unavailable. Category-specific vectors are accepted without fabricating missing categories or dimensions.

Existing DISC scoring, category and criterion estimation, simulated users, and the recommendation API are unchanged. The structured request, trip applicability, merging, conflict report, candidate extraction, and versioned IR are new.

## Input contract

```python
from app.core.preference_constraint_fusion import PreferenceConstraintFusion

result = PreferenceConstraintFusion().fuse(
    initial_preference_state=profile,
    structured_request={
        "request_id": "trip_001", "user_id": profile.user_id,
        "trip_context": {"destination": "Da Nang", "duration_days": 3,
                         "duration_nights": 2, "party_size": 1,
                         "budget": {"amount": 8000000, "currency": "VND"}},
        "requirements": [
            {"id": "R1", "target": "visit", "category": "attractions",
             "operator": "contains", "value": "Cham Museum", "modality": "must"},
            {"id": "R2", "target": "cultural_match", "category": "attractions",
             "direction": "maximize", "modality": "should"}
        ]
    },
)
json_text = result.to_json(indent=2)
assert result.from_json(json_text).to_dict() == result.to_dict()
```

`StructuredTravelRequest` accepts all eight modality evidence values: `must`, `must_not`, `should`, `should_not`, `prefer`, `optional`, `inferred`, and `unspecified`. The default request source is `explicit_request`; default scope is `current_trip`. Unknown input fields are retained by the request models and top-level profile extras are retained under `profile_evidence.unknown_fields`. `FusionValidationError.detail` has `code`, `field`, and `message`. Pydantic validation details are converted to this error at the public API boundary. VND is the native monetary unit; other uppercase three-letter currencies remain unresolved unless a sourced exchange rate is configured.

## Fusion rules

For each category, applicability starts active. Explicit exclusions, `flight_based=false`, or `duration_nights=0` deactivate flights or accommodation as appropriate. Omitted flight and accommodation fields do not imply exclusion. Domestic/international and solo/group context remain serialized, but no adjustment is inferred from those labels alone. All inactive categories retain initial weights and preferences in the IR. An all-inactive context or zero applicable weight is a structured error.

Default category weights are the original weights when all categories apply. After exclusions or with an explicitly configured multiplicative strategy:

\[w'_c = I_c w_c m_c / \sum_k I_k w_k m_k.\]

The default multiplier is 1. A multiplier requires a source and reason in `FusionConfig`; its adjustment is traced. Each available category-specific criterion vector uses:

\[\theta'_{c,j} = \theta_{c,j}\rho_{c,j}/\sum_k\theta_{c,k}\rho_{c,k}.\]

The default criterion multiplier is 1. Criterion dimensions are never derived from category weights. A zero denominator is an error. No weight value generates mandatory modality.

Preferences are keyed for duplicate detection by exact `(category, canonical target, value, polarity)`. Canonical aliases are deliberately limited to `culture → cultural_match`, `cultural_attractions → cultural_match`, `visit_type=culture → cultural_match`, and `long_transfer`/`mobility_burden → travel_distance`; no string similarity is used. A trip-specific explicit preference with the same target and a different value or polarity overrides a long-term preference for this trip. Equivalent evidence is merged, with all references preserved. A mandatory exclusion overrides an exact conflicting preference. Opposite requirements for the same target/value, incompatible mandatory equalities, and active positive/negative preference pairs are reported. Cultural-match maximization versus distance minimization is retained as a potential trade-off. Conflicts are semantic reports, not solver infeasibility claims.

Every structured requirement becomes a candidate with its original modality, source, scope, and pending binding status. Context budget is retained as a separate candidate for consistency checks; category exclusions become candidates. Expressible onboarding count/transfer values become inferred candidates. Qualitative mobility tolerance remains a preference, without an invented distance threshold. Numeric weights remain objective metadata, never constraint candidates.

## Step-by-step example

For a three-day Da Nang trip, a specialized user can carry a high attractions weight, historical themes, and a 25-minute transfer preference. A request requiring the Cham Museum and a VND 8,000,000 budget is validated. With no excluded categories, the five category weights remain exactly as onboarded. The historical theme and 25-minute transfer preference stay active; the visit and budget become `must` candidates. The transfer limit remains `inferred` evidence. ASTOR receives these separate candidate modalities and all original references. If the request also excludes flights, the flight category becomes inactive, its effective weight becomes zero, the other categories renormalize, and the original flight weight remains visible.

## ASTOR handoff and limits

Consume `constraint_candidates`, `effective_preferences`, `effective_category_weights`, `effective_criterion_weights`, `category_applicability`, `conflict_report`, and `decision_trace`. If `formalization_status` is `blocked_semantic_conflict`, obtain clarification before formalizing. Candidate `binding_status=pending` means no supplier entity or solver variable has been bound. M2.1 adds documented scalar numeric interval reasoning, scoped budget and unit normalization, criterion provenance, and an ASTOR handoff validator. See FUSION_HARDENING.md and ASTOR_HANDOFF_CONTRACT.md. The downstream module still needs broader target grammar, entity resolution, policy semantics, feasibility analysis, and priority classification. Only software correctness, not personalization quality, is evaluated here.

Run `py -m pytest -q` and `py -m examples.run_fusion_demo`. The latter writes full input/output records and metrics to `outputs/fusion_evaluation.json`. Runtime figures are machine-specific; the checks use independently specified scenario expectations.
