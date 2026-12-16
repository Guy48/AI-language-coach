# Language Coach

A local-first Spanish coach that builds exercises from ten evidence-based learning
techniques. It is built on retrieval-augmented generation, a Model Context Protocol
server and a LangGraph multi-agent workflow, and works with local or cloud models.

**Status:** phase 1 of 6. The database, learner services and model providers work, but there
are no exercises yet.

## Run it

You need [uv](https://docs.astral.sh/uv/), Node.js LTS and, for local models,
[Ollama](https://ollama.com/).

```powershell
# Terminal 1: API on http://127.0.0.1:8000
cd backend
uv run coach serve --reload

# Terminal 2: app on http://localhost:5173
cd frontend
npm install
npm run dev
```

## Choose your models

The agents use Gemini 3.5 Flash-Lite by default, which is free on Google's free tier. Google may
use free tier requests to improve its products, so use a local model for anything private.

Cloud keys are stored in your system's credential manager, never in the project:

```powershell
cd backend
uv run coach key set gemini      # asks for the key privately
uv run coach check gemini        # one small request
uv run coach check ollama        # fully local, after `ollama pull qwen3.5:2b`
uv run coach key list
```

Anthropic, OpenAI, Google Gemini, Ollama and LM Studio are supported. Each agent can use a
different model. With "Local only" turned on, the app refuses any model that doesn't run on
this computer, including the cloud models that Ollama lists next to local ones.

## Develop

- `./check.ps1` runs every lint, type and test check.
- `uv run coach eval local-models <model>...` compares Ollama models and writes a report to
  `evals/reports`.
- `uv run python -m coach.db.make_migration "reason"` writes a migration after a change to
  `db/models.py`.
- `npm run api:types` (in `frontend`) regenerates the API types after the backend changes.
