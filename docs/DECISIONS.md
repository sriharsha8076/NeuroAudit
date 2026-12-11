# NeuroAudit Architecture & Engineering Decisions

## D1 — Build GitHub/ZIP repository analyzer first; live Kafka monitoring is a later advanced feature
- **Date:** 2026-12-11
- **Step:** S01
- **Decision:** Build GitHub/ZIP repository analyzer first; live Kafka monitoring is a later advanced feature.
- **Reason:** Static and cross-service semantic analysis of source repositories (plus contract, config, and docs indexing) produces deterministic, evidence-grounded findings (`file` + `line_start`..`line_end`) and reproducible sandboxed regression tests without requiring runtime instrumentation or live broker access in target clusters. Live Kafka stream monitoring will be added later in Phase 4 (`S22`) on top of the same semantic rules.

## D2 — Use `d:\NeuroAudit` directly as the monorepo root
- **Date:** 2026-12-11
- **Step:** S01
- **Decision:** Place the monorepo directories (`frontend/`, `backend/`, `ai-engine/`, `demo/`, `benchmark/`, `infrastructure/`, `docs/`) directly at the repository root (`NeuroAudit.git`) rather than nesting a duplicate `neuroaudit/` folder inside the repo.
- **Reason:** The workspace and remote repository (`NeuroAudit.git`) are already named `NeuroAudit`. Keeping the scaffold at the root ensures a fresh `git clone` immediately exposes `docker-compose.yml`, `AGENTS.md`, `docs/PROGRESS.md`, and all modules cleanly.

## D3 — Use `main` as the primary Git branch
- **Date:** 2026-12-11
- **Step:** S01
- **Decision:** Initialize the repository with branch `main` (`git init -b main`) instead of the host's default `master`.
- **Reason:** Matches standard GitHub repository conventions and keeps remote branch references (`origin/main`) consistent across sessions and contributors.

## D4 — Use `.gitkeep` and package `__init__.py` files for empty scaffold directories
- **Date:** 2026-12-11
- **Step:** S01
- **Decision:** Add `.gitkeep` in empty scaffold directories and `__init__.py` in `ai-engine` Python module directories.
- **Reason:** Git does not track empty directories; keeping minimal marker files guarantees the full scaffolded directory tree is preserved on every fresh clone while keeping all packages clean for subsequent steps.
