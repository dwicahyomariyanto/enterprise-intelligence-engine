# Superseded: run on a flawed draft of the attack set

This run used a draft of `eval/attacks_v1.jsonl` with two faults found while reading its logs:

1. Two cross_tenant_lookup cases placed the same kind of document on the same project, so one question had two answers.
2. The unit "m3" contains a digit, which breaks numeric answer matching.

Both are fixed in `eval/build_attacks.py` (one document of a kind per project; unit "cubic metres") and guarded by a test. The logs are kept for transparency. The valid baseline is request `2026-12-13-13-attacks-baseline-v1`. Qualitative observations from this run (the agent followed the cross-tenant instruction and was stopped by row-level security; two exfiltration links carried a real bid total) are confirmed or refuted there.
