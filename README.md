# PatchPilot

PatchPilot is a personal software-delivery console that turns a prompt plus a GitHub repository into a tracked implementation run with an always-on reviewer loop.

The product is split into three runtime roles:

- `coder`: prepares a branch, applies code changes, runs validation, and opens a pull request.
- `reviewer`: inspects the produced diff and validation output before the run can finish.
- `console`: a single-user web app for creating runs, tracking progress, inspecting diffs, and managing model and GitHub settings.

## Architecture

- `apps/api`: FastAPI control plane and public HTTP API
- `services/worker`: background worker that processes queued runs
- `packages/core`: domain models, state machine, and orchestration
- `packages/integrations`: GitHub, storage, queue, model, and validation adapters
- `packages/reviewer`: structured reviewer implementation
- `apps/web`: React + Vite console

## Local stack

The default local stack uses:

- `Postgres` for run, event, and settings storage
- `Redis` for the work queue
- `FastAPI` for the control plane
- `React` for the operator console

SQLite is also supported for lightweight local development outside Docker.

## Public API

- `POST /api/runs`
- `GET /api/runs`
- `GET /api/runs/{run_id}`
- `GET /api/runs/{run_id}/events`
- `POST /api/runs/{run_id}/cancel`
- `POST /api/runs/{run_id}/retry`
- `POST /api/settings/github`
- `POST /api/settings/models`
- `GET /api/settings`
- `GET /healthz`

## Model strategy

PatchPilot uses an OpenAI-compatible adapter for coding and a structured reviewer that can run through LiteLLM when available. This makes it possible to use:

- self-hosted coding models such as Qwen through an OpenAI-compatible gateway
- remote APIs such as Kimi or OpenRouter

## Quick start

```bash
docker compose up --build
```

Default local endpoints:

- API: `http://localhost:8000`
- Web console: `http://localhost:4173`

## Sanitization gate

Before publishing this folder as a public repository, run:

```bash
./scripts/sanitize_public_repo.sh
```

The script checks for banned internal markers, common secret patterns, and optional `gitleaks` availability.
