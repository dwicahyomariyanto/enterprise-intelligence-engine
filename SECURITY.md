# Security policy

## Reporting a vulnerability

Please do not open a public issue for security problems. Use GitHub's
"Report a vulnerability" (private security advisory) on this repository.
Include the affected component, steps to reproduce and the impact you expect.

## Scope

This repository is a portfolio proof of concept. It ships only synthetic,
fictional data. No real client documents, credentials or personal data may be
committed; `.gitignore` excludes `.env`, `data/private/` and `data/raw/`.

## Security design

Security targets are defined in `docs/BRIEF.md` and tested through the attack
categories of the evaluation set (`eval/`): cross-tenant access, role-based
document access, prompt injection inside documents and unauthorized actions.
