# Third-party licenses

Every component is checked for commercial use before it enters the repository (see the licensing policy in the project standard). Copyleft licenses are flagged for review.

## Runtime dependencies

| Component | Version | License | Commercial use | Notes |
| --- | --- | --- | --- | --- |
| pydantic, pydantic-core | 2.x | MIT | Yes | |
| PyYAML | 6.x | MIT | Yes | |
| pg8000 | 1.31 | BSD-3-Clause | Yes | Chosen over psycopg (LGPL-3.0) to avoid a copyleft review |
| scramp (pg8000 dependency) | 1.5 | MIT-0 | Yes | |
| python-dateutil (pg8000 dependency) | 2.x | Apache-2.0 or BSD-3-Clause | Yes | |
| asn1crypto (scramp dependency) | 1.5 | MIT | Yes | |

## Services

| Component | License | Commercial use | Notes |
| --- | --- | --- | --- |
| PostgreSQL 16 | PostgreSQL License (permissive) | Yes | Decision D1 |

## Development only (not shipped)

| Component | License |
| --- | --- |
| pytest | MIT |
| ruff | MIT |
| pip-audit | Apache-2.0 |

## Models used in experiments (called over an API, not redistributed)

| Model | License | Commercial use | Provider terms |
| --- | --- | --- | --- |
| openai/gpt-oss-20b | Apache-2.0 | Yes | Groq free tier (decision D4) |
| openai/gpt-oss-120b | Apache-2.0 | Yes | Groq free tier (decision D4) |

## Pending review

- Chat frontend (Open WebUI vs LibreChat): decision D5, Phase 5.
