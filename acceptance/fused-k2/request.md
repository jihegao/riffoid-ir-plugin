# Fused K=2 natural-language acceptance case

Input request used for the fused Business IR example:

> One F35 aircraft flies one 20-minute sortie at 00:20. The aircraft has one
> radar component with two identical LRU instances. Configure 1-out-of-2
> redundancy, identical exponential failure rates of 0.5 per flight hour, and a
> 10-minute non-replacement repair for either instance. Use a 60-minute horizon.

Expected compiled Plan:

- `plan_version = aircraft-support-plan/v1alpha2`
- `reliability_policy = instance-redundancy/v1`
- `components = []`
- one `component_group` with `redundancy_kind = k_out_of_n`, `redundancy_k = 1`,
  `redundancy_n = 2`
- two `component_instances`

Files:

- `business-ir.json` — sealed Business IR generated from the request.
- `plan.json` — fused Plan compiled by `sim-engine-compiler 0.1.0`.
- `compile-report.json` — compiler report for the same bundle.
