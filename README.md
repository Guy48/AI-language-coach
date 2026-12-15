# Language Coach

A local-first Spanish coach that builds exercises from ten evidence-based learning
techniques. It is built on retrieval-augmented generation, a Model Context Protocol
server and a LangGraph multi-agent workflow, and works with local or cloud models.

**Status:** phase 0 of 6. Both apps start, but there are no exercises yet.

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

## Develop

- `./check.ps1` runs every lint, type and test check.
- `npm run api:types` (in `frontend`) regenerates the API types after the backend changes.
