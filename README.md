# Language Coach

A local-first language coach that builds exercises from ten evidence-based learning techniques.
It is built on retrieval-augmented generation, a Model Context Protocol server and a LangGraph
multi-agent workflow, and works with local or cloud models.

**Status:** phase 2 of 6. You can choose a language, download its materials and search the
knowledge base. The MCP server, agents and exercises come next.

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

## Choose a language

The app contains no language materials. When you pick a language, it lists what it needs, with
sizes and licences, and downloads nothing until you agree. You can learn several at once.

Spanish is the only language so far. Adding another means adding a folder, not changing the app:
see [languages/README.md](languages/README.md).

From the command line, `uv run coach language install es` does the same, and asks first.

## How the knowledge base works

1. **Sources:** the ten techniques in [language-learning-techniques.md](language-learning-techniques.md),
   their 18 research papers, and each language's grammar notes and 3,000 most common words.
2. **Chunking:** documents are split on sentences into pieces the embedding model can read in
   full. Each piece keeps its document's title.
3. **Indexing:** vectors go into `sqlite-vec` and keywords into SQLite FTS5, all in one local file.
4. **Retrieval:** vector and keyword results are merged by reciprocal rank fusion. The search
   returns whole documents, along with the papers to cite.
5. **Measurement:** on questions written after the design was fixed, the right document is in the
   top 5 for 87%. See [evals/README.md](evals/README.md) for what was tried.

```powershell
uv run coach search "why should I test myself"
uv run coach search "when do I use estar" --language es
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

Gemini and Ollama have been tested with real models. The Anthropic, OpenAI and LM Studio
connections have only been tested against simulated replies.

## Develop

- `./check.ps1` runs every lint, type and test check.
- `uv run coach eval local-models <model>...` compares Ollama models and writes a report to
  `evals/reports`.
- `uv run python -m coach.db.make_migration "reason"` writes a migration after a change to
  `db/models.py`.
- `npm run api:types` (in `frontend`) regenerates the API types after the backend changes.
