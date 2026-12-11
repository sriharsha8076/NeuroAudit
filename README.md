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
  -> Hybrid RAG + Graph Expansion + Reranking
  -> LLM Investigation (structured JSON diagnosis + claim-level citations)
  -> Sandbox Test Generation & Execution (SUSPECTED -> VERIFIED)
  -> Dashboard & Reports
```

## Tech Stack

- **Frontend:** React + Vite + Tailwind CSS
- **Backend:** Java 17, Spring Boot, Spring Security (JWT), PostgreSQL, Flyway
- **AI Engine:** Python 3.11+, FastAPI, LangGraph / LangChain, Pydantic
- **LLM & Retrieval:** Gemini API (structured JSON), BGE-M3 embeddings, BM25 (`rank_bm25`), Qdrant, Neo4j, `bge-reranker`
- **Streaming & Infra:** Apache Kafka, Docker Compose (with AWS EC2 deployment in Phase 4)
- **Testing & Evaluation:** JUnit 5, Testcontainers, pytest, RAGAS + custom benchmark

## Repository Layout

```text
NeuroAudit/
├── frontend/                   # React + Vite + Tailwind dashboard
├── backend/neuroaudit-api/     # Spring Boot REST API & job orchestrator
├── ai-engine/                  # Python FastAPI semantic analysis & RAG engine
│   ├── ingestion/
│   ├── parsers/
│   ├── embeddings/
│   ├── retrieval/
│   ├── graph/
│   ├── semantic_rules/
│   ├── detection/
│   ├── agents/
│   ├── test_generation/
│   └── evaluation/
├── demo/chargesphere/          # Demo EV charging microservices app
├── benchmark/                  # Evaluation datasets & ground-truth labels
│   ├── valid_events/
│   ├── corrupted_events/
│   └── expected_results/
├── infrastructure/             # Service configs (kafka, postgres, qdrant, neo4j)
├── docs/                       # Engineering progress, handoff, decisions & docs
├── docker-compose.yml          # Infrastructure & platform compose definition
├── .env.example                # Environment variable template (copy to .env)
├── AGENTS.md                   # Agent instructions & project rules
└── GEMINI.md                   # Identical copy of AGENTS.md
```

## Quick Start (Current Status: Step S01)

1. Copy `.env.example` to `.env` and fill in your credentials (`GEMINI_API_KEY`, DB passwords). Never commit `.env`.
2. Track progress and current state in:
   - [`docs/PROGRESS.md`](docs/PROGRESS.md)
   - [`docs/HANDOFF.md`](docs/HANDOFF.md)
   - [`docs/DECISIONS.md`](docs/DECISIONS.md)
3. Validate the infrastructure Compose configuration:
   ```bash
   docker compose config
   ```
