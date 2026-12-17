# Language Coach

Four AI agents plan, write and grade language exercises, based on learning techniques with
research behind them. It runs on your own computer, with the language model you choose.

The project is about three things:

- **[Multi-agent workflow](backend/src/coach/agents):** a LangGraph graph where models write and
  code checks. Bad questions are left out, and a bad draft is sent back with the reasons.
- **[Model Context Protocol](backend/src/coach/mcp_server):** agents can only reach data through an
  MCP server, and each one gets only the tools it needs. Claude Desktop can use the same server.
- **[Retrieval-augmented generation](backend/src/coach/rag):** hybrid search over grammar notes and
  research papers, tested on questions with known answers. Exercises are written from what it
  finds, and you can ask it questions yourself.

Short on time? Read the graph in [make.py](backend/src/coach/agents/make.py), the tools in
[server.py](backend/src/coach/mcp_server/server.py) and the search in
[search.py](backend/src/coach/rag/search.py).

![The home screen, with a greeting in the language being learned and the learner's progress](docs/home.png)

## How the agents work

```mermaid
flowchart TB
    learning[Learning agent<br/>picks a topic] --> retrieval[Retrieval agent<br/>finds material]
    retrieval --> generation[Generation agent<br/>writes the exercise]
    generation --> check{Code checks<br/>the draft}
    check -- good --> exercise([Exercise])
    check -- "bad, up to 2 times" --> generation
    check -- "bad again" --> failure([Says why it failed])
    exercise --> rules{Code grades<br/>what it can}
    rules -- unclear answers --> evaluation[Evaluation agent<br/>grades the rest]
    rules -- all clear --> save[(Saved)]
    evaluation --> save
    save -. mistakes guide the next topic .-> learning
```

- **Code decides what it can.** It schedules word reviews, checks drafts and grades exact answers.
  Models only do what takes language skill.
- **Only the Retrieval agent chooses its own tools.** For the others, code calls the tools and the
  model makes one decision. That makes the workflow predictable.
- **Grammar rules come straight from the notes.** The model only writes the sentences to translate,
  so it can't teach a wrong rule.
- **Nothing unchecked reaches the learner.** Code can't judge grammar, but it catches text in the
  wrong language, words that are too hard, and questions that give away the answer. If three drafts
  fail, the app says why instead of showing a bad exercise.
- **Papers are cited by ID,** so a model can't make up a link.

**Ask** is the shortest path through the same parts, in [ask.py](backend/src/coach/agents/ask.py):
search the notes through MCP, let a model answer from them, and show which ones it used. If it
used none, the app says that its notes don't cover the question.

A grammar exercise after grading, and how it was made. Code rejected the first draft here, because two
answers were already in the note:

<img src="docs/exercise.png" width="400" align="top" alt="A grammar note, four translations, and a correction with its explanation"> <img src="docs/how-it-was-made.png" width="400" align="top" alt="The tools each agent used, what it decided, and why the first draft was rejected">

## The MCP server

| Tool | Learning | Retrieval | Evaluation | Outside apps |
|---|:-:|:-:|:-:|:-:|
| `coach_get_profile` | ✓ | | | ✓ |
| `coach_get_practice_words` | ✓ | | | ✓ |
| `coach_get_history` | ✓ | | | ✓ |
| `coach_list_grammar` | ✓ | | | ✓ |
| `coach_search_knowledge` | | ✓ | | ✓ |
| `coach_find_sentences` | | ✓ | | ✓ |
| `coach_get_grammar_point` | | ✓ | | ✓ |
| `coach_search_vocabulary` | | | | ✓ |
| `coach_record_result` | | | ✓ | |

Each server belongs to one learner. No tool takes a learner ID, so a model can't ask for someone
else's data. The Generation agent has no tools at all, and outside apps can only read.

Outside apps also get every grammar note as an MCP resource, and a prompt that starts a short practice
session.

To use it in Claude Desktop, add this to `claude_desktop_config.json` with your own path:

```json
{"mcpServers": {"language-coach": {
  "command": "uv",
  "args": ["--directory", "C:\\path\\to\\language-coach\\backend", "run", "coach", "mcp"]
}}}
```

## Results

| Test, with Gemini 3.5 Flash-Lite | Result |
|---|---|
| The right document is in the top 5, on 29 questions about learning Spanish never used for tuning | 83% hybrid, 79% keyword, 72% vector |
| Evaluation agent, on translations labelled right or wrong | Spanish 24 of 24, German 12 of 12, French 12 of 12 |

These sets are small: one search question is worth 3 points. Search was only measured in Spanish, and
keyword search can beat hybrid by one question. [evals/](evals/README.md) explains when, and why the
app still uses hybrid search.

## Run it

You need [uv](https://docs.astral.sh/uv/) and Node.js, on Windows, Linux, or a Mac with an Apple chip
and macOS 14 or newer. uv downloads the right Python if you don't have it.

```powershell
# Terminal 1
cd backend
uv run coach serve

# Terminal 2
cd frontend
npm install
npm run dev               # open http://localhost:5173
```

Then open **Settings** to choose the AI model: Gemini, OpenAI, Claude, or a local one through
[Ollama](https://ollama.com). You can switch at any time, without a restart. The app tries the model
first, and saves it with its key in `backend/.env` on your computer. Until you choose one, only word
reviews work.

You can learn Spanish, German or French. When you pick one, the app lists what it needs to download
and asks first. It never downloads anything for a language you didn't pick.
[Adding another](languages/README.md) takes a folder, and usually no code.

**Settings** also has the language, your level, your name, the number of words per review, and a light
or dark look.

## Tests

No test needs the internet, an API key or a real model. They use a made-up language and a fake
model that gives prepared replies.

| Layer | What it shows | Command, in `backend` or `frontend` |
|---|---|---|
| [Unit](backend/tests/unit) | The rules written in code are right: grading, splitting text, choosing words. The grammar notes and papers are complete | `uv run pytest tests/unit` |
| [Integration](backend/tests/integration) | The agents, MCP server, search, database and API work together, also when the model fails | `uv run pytest tests/integration` |
| [Browser](frontend/e2e) | The page works from the first visit to a graded exercise, with a model and without one | `npm run e2e` |

How good the models' answers are is measured separately, in [evals/](evals/README.md).

`./check.ps1` runs all of them, along with linting and type checks. It needs PowerShell 7 on Linux and
Mac. The browser tests use Microsoft Edge, or Chrome if you set `PW_CHANNEL=chrome`, and at least 95%
of the backend's code has to be covered. GitHub Actions runs the same script on Linux and macOS for
every push.

## Limits

- The grammar notes haven't been reviewed by a fluent speaker yet. Spanish has 40, from A1 to B2.
  German and French have 15 each, for A1 and A2.
- It has no login, so it only listens on your own computer.
- The automatic checks pass on a Mac, but nobody has tried the app there with a real model yet.
- Gemini 3.5 Flash-Lite is the model it was built with. A small local one, `qwen3.5:2b`, took one
  to two minutes for an exercise on a laptop, and wrote German with mistakes. OpenAI and Claude were
  only tested with a wrong key.

## Licence

The code and the grammar notes are under the [MIT licence](LICENSE). The materials that the app
downloads for a language have their own licences, which it shows before you agree.
