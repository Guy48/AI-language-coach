# Language Coach

A local-first language coach that builds exercises from ten evidence-based learning techniques.
It is built on retrieval-augmented generation, a Model Context Protocol server and a LangGraph
multi-agent workflow, and works with local or cloud models.

**Status:** phase 5 of 6. Everything below works. A wider evaluation of the agents and models
comes next.

![A finished conversation, with corrections written above the learner's words](docs/conversation.png)

*The screenshot uses the tests' made-up language.*

| Exercise | What you do | Built on |
|---|---|---|
| Word review | Type the missing words in real sentences | Spaced repetition, active recall, varied contexts |
| Grammar practice | Read a short rule, then translate sentences that use it | Explicit instruction, language production, feedback |
| Read and understand | Read a short text with words you're learning, then answer questions | Comprehensible input, varied contexts, spaced repetition |
| Conversation | Reach three goals in a chat by asking the other person | Interaction, language production, feedback |
| Write and improve | Write a short text, get it marked, then write it again | Task repetition, language production, feedback |

Every exercise shows the research behind it and how the agents made it. A five-minute starting
test finds your level, and a progress page follows your words and grammar.

One of the ten techniques, phonetic perception training, has no exercise yet. It needs recorded
voices and sound pairs for each language.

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
5. **Measurement:** on 30 questions that were never used to tune the search, the right document is
   in the top 5 for 83%. See [evals/README.md](evals/README.md) for what was tried.

```powershell
uv run coach search "why should I test myself"
uv run coach search "when do I use estar" --language es
```

## How the agents work

```mermaid
flowchart LR
    start([Start]) --> learning[Learning agent<br/>picks a topic]
    learning --> retrieval[Retrieval agent<br/>finds the note and research]
    retrieval --> generation[Generation agent<br/>writes the exercise]
    generation --> check{Checks<br/>in code}
    check -- passed --> exercise([Exercise])
    check -- "rejected, with reasons" --> generation
    check -- rejected twice --> note[Ready-made examples]
    note --> exercise
    exercise --> rules{Graded by rule?}
    rules -- every answer --> save[(Saved through MCP)]
    rules -- unclear, or a longer text --> evaluation[Evaluation agent<br/>gives feedback]
    evaluation --> save
    save -. mistakes guide the next topic .-> learning
```

Two LangGraph graphs do this, in [make.py](backend/src/coach/agents/make.py) and
[grade.py](backend/src/coach/agents/grade.py).

- **One design for every exercise.** They share the graphs, the content format and the checks.
  An exercise is an entry in [catalog.py](backend/src/coach/exercises/catalog.py).
- **Code decides what it can.** It schedules reviews, checks drafts and grades exact answers.
  Models do the parts that take language skill. Most exercises take 4 or 5 requests, and a
  conversation takes one more for each message.
- **Drafts are checked before anyone sees them.** Code rejects an exercise in the wrong language,
  with an answer given away, or citing a paper that wasn't retrieved. The agent is told why and
  tries again once.
- **Model calls have backups.** With no model, or an overloaded one, the topic is chosen by rule
  and the exercise comes from grammar notes and real sentences. Only Conversation and Write and
  improve can't work without a model, and they say so.
- **Feedback is checked too.** Corrections of words the learner never wrote are dropped.
- **Conversations are remembered** by LangGraph's checkpointer, so a chat survives a restart.
- **Unsure is an answer.** If an answer can't be judged, the learner is told so. It isn't marked
  wrong and doesn't affect their progress.
- **Everything is visible.** "How this was made" under each exercise lists every decision, tool
  call, model request and check.

Word review needs no model at all.

## The MCP server

Agents reach learner data and knowledge only through MCP tools, and outside apps can use the
same server.

| Tool | What it does | Learning | Retrieval | Generation | Evaluation |
|---|---|:-:|:-:|:-:|:-:|
| `coach_get_profile` | Level, word counts and weak grammar | ✓ | | | |
| `coach_get_practice_words` | Words due for review, then new ones | ✓ | | | |
| `coach_get_history` | Latest answers and mistakes | ✓ | | | |
| `coach_list_grammar` | Grammar topics by level | ✓ | | | |
| `coach_search_knowledge` | Techniques, research and grammar notes | | ✓ | | |
| `coach_get_grammar_point` | One full grammar note | | ✓ | | ✓ |
| `coach_search_vocabulary` | A word by form or meaning | | | ✓ | ✓ |
| `coach_find_sentences` | Real sentences that use a word | | | ✓ | |
| `coach_record_result` | Saves an exercise result | | | | ✓ |
| `coach_review_word` | Saves a word review (outside apps only) | | | | |

There are also resources (`coach://profile`, `coach://techniques` and
`coach://grammar/{language}/{key}`) and two prompts, `practice_session` and `explain_technique`.

- **One learner per server.** The app chooses the learner when the server starts. No tool takes a
  learner ID, so a model can't ask for someone else's data.
- **Least privilege.** Each agent gets a server with only the tools ticked above. The others
  don't exist there, so a confused or manipulated model can't call them.
- **Read-only for outside apps** unless you add `--allow-changes`.
- **Useful errors.** A wrong argument comes back with what to do instead, so a model can correct
  itself.

To connect Claude Desktop, add this to `claude_desktop_config.json` with your own path:

```json
{
  "mcpServers": {
    "language-coach": {
      "command": "uv",
      "args": ["--directory", "C:\\path\\to\\language-coach\\backend", "run", "coach", "mcp"]
    }
  }
}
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

- `./check.ps1` runs every lint, type and test check, including browser tests of the whole app
  with a scripted model. They use Microsoft Edge. Set `PW_CHANNEL=chrome` to use Chrome.
- `uv run coach eval local-models <model>...` compares Ollama models and writes a report to
  `evals/reports`.
- `uv run python -m coach.db.make_migration "reason"` writes a migration after a change to
  `db/models.py`.
- `npm run api:types` (in `frontend`) regenerates the API types after the backend changes.
