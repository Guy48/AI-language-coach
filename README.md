# Language Coach

Four AI agents plan, write and grade language exercises, based on learning techniques with
research behind them. It runs on your own computer, with the language model you choose.

The project is about three things:

- **[Multi-agent workflow](backend/src/coach/agents):** a LangGraph graph where models write and
  code checks. A bad draft is sent back once with reasons, then replaced by a backup.
- **[Model Context Protocol](backend/src/coach/mcp_server):** agents can only reach data through an
  MCP server, and each one gets only the tools it needs. Claude Desktop can use the same server.
- **[Retrieval-augmented generation](backend/src/coach/rag):** hybrid search over grammar notes and
  research papers, tested on questions with known answers. Exercises are written from what it
  finds, and you can ask it questions yourself.

![The home screen, with a greeting in the language being learned and the learner's progress](docs/home.png)

## How the agents work

```mermaid
flowchart LR
    learning[Learning agent<br/>picks a topic] --> retrieval[Retrieval agent<br/>finds material]
    retrieval --> generation[Generation agent<br/>writes the exercise]
    generation --> check{Code checks<br/>the draft}
    check -- good --> exercise([Exercise])
    check -- "bad, first time" --> generation
    check -- "bad again" --> backup[Ready-made<br/>examples] --> exercise
    exercise --> rules{Code grades<br/>what it can}
    rules -- unclear answers --> evaluation[Evaluation agent<br/>grades the rest]
    rules -- all clear --> save[(Saved)]
    evaluation --> save
    save -. mistakes guide the next topic .-> learning
```

- **Code decides what it can.** It schedules word reviews, checks drafts and grades exact answers.
  Models only do what takes language skill.
- **Only the Retrieval agent chooses its own tools.** For the others, code calls the tools and the
  model makes one decision. That makes the workflow predictable, and workable with small models.
- **There is always an exercise.** If a model fails, or its draft is rejected twice, code takes over.
- **Papers are cited by ID,** so a model can't make up a link.

**Ask** is the shortest path through the same parts, in [ask.py](backend/src/coach/agents/ask.py):
search the notes through MCP, let a model answer from them, and show which ones it used. If it
used none, the app says that its notes don't cover the question.

Every exercise shows how it was made:

<img src="docs/how-it-was-made.png" width="480" alt="The tools each agent used, and what it decided">

## The MCP server

| Tool | Learning | Retrieval | Evaluation | Outside apps |
|---|:-:|:-:|:-:|:-:|
| `coach_get_profile` | ✓ | | | ✓ |
| `coach_get_practice_words` | ✓ | | | ✓ |
| `coach_get_history` | ✓ | | | ✓ |
| `coach_list_grammar` | ✓ | | | ✓ |
| `coach_search_knowledge` | | ✓ | | ✓ |
| `coach_find_sentences` | | ✓ | | ✓ |
| `coach_get_grammar_point` | | ✓ | ✓ | ✓ |
| `coach_search_vocabulary` | | | | ✓ |
| `coach_record_result` | | | ✓ | |

Each server belongs to one learner. No tool takes a learner ID, so a model can't ask for someone
else's data. The Generation agent has no tools at all, and outside apps can only read.

To use it in Claude Desktop, add this to `claude_desktop_config.json` with your own path:

```json
{"mcpServers": {"language-coach": {
  "command": "uv",
  "args": ["--directory", "C:\\path\\to\\language-coach\\backend", "run", "coach", "mcp"]
}}}
```

## Results

| Test, in Spanish with Gemini 3.5 Flash-Lite | Result |
|---|---|
| The right document is in the top 5, on 29 questions never used for tuning | 83% hybrid, 79% keyword, 72% vector |
| Evaluation agent, on 24 translations labelled right or wrong | 24 graded correctly |

These sets are small: one search question is worth 3 points. See [evals/](evals/README.md).

## Run it

You need [uv](https://docs.astral.sh/uv/) and Node.js.

```powershell
# Terminal 1
cd backend
copy .env.example .env    # then add your API key
uv run coach serve

# Terminal 2
cd frontend
npm install
npm run dev               # open http://localhost:5173
```

When you pick a language, the app lists what it needs to download and asks first. Spanish is the
only one so far. [Adding another](languages/README.md) takes a folder, and no code.

`./check.ps1` runs every check, including browser tests with a fake model in Microsoft Edge.
GitHub Actions runs the same script on every push.

## Limits

- The Spanish grammar notes haven't been reviewed by a fluent speaker yet.
- It has no login, so it only listens on your own computer.
- Only Gemini has been tested for real. LangChain also supports Anthropic, OpenAI and Ollama.

## Licence

The code and the grammar notes are under the [MIT licence](LICENSE). The materials that the app
downloads for a language have their own licences, which it shows before you agree.
