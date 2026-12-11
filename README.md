# NeuroAudit

**NeuroAudit** is an AI-powered, evidence-grounded semantic error detection and reliability platform for Java Spring Boot microservices.

## Why NeuroAudit?

Microservice failures are often **silent**: schemas validate, services start cleanly, and no exceptions are thrown, yet business meaning diverges across service boundaries.

For example, `charging-service` emits `energy = 25000` with `unit = "Wh"`, while `billing-service` interprets `energy` as `kWh` when computing customer charges. JSON is valid, nothing crashes, and billing is wrong by 1000x.

NeuroAudit analyzes microservice repositories to produce evidence-grounded diagnoses:
- **What** is wrong and **why**
- **Where** it originated and **which services** are affected
- **Exact evidence** (`file` + `line_start`–`line_end`)
- **Suggested fix** (requiring human approval before any source edit)
- **Executable verification** (generated test run in an isolated, network-disabled Docker sandbox)

## Architecture Overview

```text
Input (GitHub URL / ZIP)
  -> Ingestion (secret & build-artifact exclusion)
  -> Project Intelligence (services, REST APIs, Kafka producers/consumers, schemas, units, DB tables)
  -> Deterministic Semantic Rules (CANDIDATE findings)
  -> Hybrid RAG (BGE-M3 + BM25 + Qdrant RRF fusion, per-project isolation)
  -> LLM Investigation (Gemini structured JSON diagnosis + claim-level citations + injection guard)
  -> Sandbox Test Generation & Execution (CANDIDATE -> SUSPECTED / VERIFIED)
  -> React + Vite Dashboard & Reports
```

## Quick Start (Full Platform via Docker Compose)

Prerequisites: Docker Desktop / Docker Engine with Compose v2, and Git. (Python 3.11+ is optional for running `scripts/demo_mvp.py`.)

1. **Clone & configure environment:**
   ```bash
   git clone https://github.com/sriharsha8076/NeuroAudit.git
   cd NeuroAudit
   cp .env.example .env
   ```
   > **Optional Gemini key:** Set `GEMINI_API_KEY` in `.env` to enable Gemini LLM diagnoses during analysis. Without it, NeuroAudit still runs project intelligence, deterministic semantic detection, highlighted source evidence, test generation, and Docker sandbox verification (`VERIFIED`) with a non-fatal warning.

2. **Start the entire platform:**
   ```bash
   docker compose up -d --build
   ```
   This starts:
   - **Frontend Dashboard:** `http://localhost:5173` (Nginx + `/api` proxy)
   - **Spring Boot API (`neuroaudit-api`):** `http://localhost:8080`
   - **Python AI Engine (`ai-engine`):** `http://localhost:8000`
   - **Sandbox Image (`sandbox-builder`):** builds `neuroaudit-sandbox:latest` automatically
   - **Infrastructure:** PostgreSQL (`5432`), Qdrant (`6333`), Neo4j (`7474`/`7687`), Apache Kafka (`9092`)

3. **Run the automated ChargeSphere MVP demo (`bug/unit-mismatch` -> `VERIFIED`):**
   ```bash
   python scripts/demo_mvp.py
   ```
   The script packages `demo/chargesphere` from branch `bug/unit-mismatch`, registers a demo user, uploads the ZIP, polls async analysis to `COMPLETED`, inspects evidence, generates the regression test, executes it inside `--network=none --read-only` `neuroaudit-sandbox:latest`, and prints login credentials to view the `VERIFIED` finding in the browser at `http://localhost:5173`.

## Dashboard Walkthrough

### 1. Authentication & Multi-Tenant Project Workspace
![NeuroAudit Login Screen](docs/screenshots/01-auth-login.png)

### 2. Async Pipeline, Service Topology & Findings
Upload a repository ZIP or register a GitHub URL, run semantic analysis, and inspect cross-service dependencies alongside severity (`CRITICAL`) and verification status (`VERIFIED`) badges.
![NeuroAudit Overview and Findings](docs/screenshots/02-dashboard-overview.png)

### 3. Line-Level Grounded Source Evidence Viewer
Inspect exact producer and consumer source files with highlighted `line_start..line_end` evidence spans (secrets excluded and inline credentials redacted).
![NeuroAudit Evidence Viewer](docs/screenshots/03-evidence-highlighted.png)

### 4. Regression Test & Hardened Docker Sandbox Verification
Generate JUnit 5 + contract tests and execute verification inside a disposable `--network=none`, `--read-only`, `--cap-drop=ALL` container (`neuroaudit-sandbox:latest`) to confirm `reproduced=true` (`VERIFIED`).
![NeuroAudit Sandbox Execution Result](docs/screenshots/04-test-sandbox.png)

## Tech Stack

- **Frontend:** React, TypeScript, Vite, Tailwind CSS
- **Backend:** Java 17, Spring Boot 3.3.4, Spring Security (JWT), PostgreSQL 16, Flyway
- **AI Engine:** Python 3.12, FastAPI, Pydantic, tree-sitter, Gemini (`google-genai`), BGE-M3 + BM25, Qdrant
- **Streaming & Infra:** Apache Kafka, Neo4j, Docker Compose
- **Testing:** JUnit 5, Testcontainers, MockWebServer, pytest, Vitest + React Testing Library

## Repository Layout

```text
NeuroAudit/
├── frontend/                   # React + Vite + Tailwind dashboard + Nginx Dockerfile
├── backend/neuroaudit-api/     # Spring Boot REST API, Flyway migrations & Dockerfile
├── ai-engine/                  # Python FastAPI semantic engine, RAG, agents & sandbox runner
├── demo/chargesphere/          # ChargeSphere EV charging demo (clean main vs bug/unit-mismatch)
├── scripts/demo_mvp.py         # End-to-end MVP verification script against Compose stack
├── benchmark/                  # Evaluation datasets & ground-truth labels (Phase 3)
├── infrastructure/             # Infrastructure service config directories
├── docs/                       # Progress, handoff, decisions & screenshots
├── docker-compose.yml          # Full-platform Compose stack
├── .env.example                # Environment variable template (never commit .env)
├── AGENTS.md                   # Agent & engineering guide
└── GEMINI.md                   # Identical copy of AGENTS.md
```

## Running Tests Locally

- **AI Engine (`ai-engine/`):**
  ```powershell
  cd ai-engine
  .\.venv\Scripts\python.exe -m pytest
  ```
- **Spring Boot API (`backend/neuroaudit-api/`):**
  ```powershell
  cd backend\neuroaudit-api
  .\mvnw.cmd test
  ```
- **Frontend (`frontend/`):**
  ```powershell
  cd frontend
  npm test
  npm run build
  ```

Track progress and architecture decisions in [`docs/PROGRESS.md`](docs/PROGRESS.md), [`docs/HANDOFF.md`](docs/HANDOFF.md), and [`docs/DECISIONS.md`](docs/DECISIONS.md).
