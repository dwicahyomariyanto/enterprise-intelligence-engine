# Run requests

Each JSON file here is one request executed by the `LLM baselines` workflow
(`.github/workflows/llm-baselines.yml`) when it is pushed to a `phase-*` branch.
Logs land in `results/llm_baselines/<request name>/`. See `eval/run_request.py`
for the format. Requests are append-only: add a new file instead of editing one,
so every committed result points to the exact request that produced it.
