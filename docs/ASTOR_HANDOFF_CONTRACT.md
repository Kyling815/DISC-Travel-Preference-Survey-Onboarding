# ASTOR Handoff Contract (M2.1)

Call `prepare_astor_input(fused_ir)` from `app.core.astor_handoff` with an IR object, dictionary, or JSON string. The returned `AstorInput` can be serialized with `to_json()`.

The handoff exposes the schema and request identities, normalized trip context, effective category weights, original global criterion vector, resolved category criterion vectors and provenance, active preferences, all constraint candidates, priority evidence, conflict report, unresolved references, decision trace, and readiness status. Candidate records retain original and normalized value/unit, measurement scope, period, modality, source, request scope, evidence references, and pending binding state. Individual monetary cap semantics remain in `original_measurement_scope` even when the aggregate comparison value is per group.

Readiness states:

- `invalid_ir`: schema, identifiers, modality, evidence, units, scope, or semantic objective identity fail validation.
- `requires_clarification`: mandatory semantic or numeric contradiction, excluded-category mandatory request, or unresolved numeric normalization/semantic interpretation.
- `ready_with_pending_data_binding`: valid formalization evidence, with candidate or POI binding still pending.
- `ready_for_formalization`: validated evidence with no pending binding or clarification.

A named POI such as `Cham Museum` retains its surface form and pending binding status. No canonical POI ID is guessed. The future data-binding module must resolve names, verify entity identity, and validate candidate availability. ASTOR must classify priorities and construct typed AST nodes; Fusion supplies modality evidence but does not classify Hard/Strong Soft/Weak Soft tiers. A high DISC category weight has no mandatory implication.

Example:

```python
from app.core.preference_constraint_fusion import PreferenceConstraintFusion
from app.core.astor_handoff import prepare_astor_input

ir = PreferenceConstraintFusion().fuse(profile, structured_request)
handoff = prepare_astor_input(ir)
if handoff.readiness_status == "requires_clarification":
    # Ask for clarification before formalization.
    ...
```

A valid visit requirement with unresolved POI identity yields `ready_with_pending_data_binding`. Two contradictory mandatory bounds yield `requires_clarification`; both candidates and their source IDs remain in the handoff. Unsupported requirements remain present, marked pending semantic validation. The adapter never drops or relaxes them.
