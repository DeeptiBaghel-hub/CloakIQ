---
title: Database Migration Rules
department: engineering
---

# Database Migration Rules

Migrations must be backward compatible with the previous release. Every migration runs in staging for at least 24 hours before it reaches production. No migrations are run during a release freeze. Destructive changes such as dropping a column need a two-step rollout across 2 releases.
