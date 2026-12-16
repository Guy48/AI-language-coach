# Evaluations

Each report in `reports/` comes from a command, so you can reproduce it:

```powershell
cd backend
uv run coach eval retrieval                    # needs Spanish installed, uses no language model
uv run coach eval agents tools                 # questions answered with the MCP tools
uv run coach eval agents grading               # labelled answers for the Evaluation agent
uv run coach eval agents exercises             # two exercises made by all the agents
uv run coach eval local-models qwen3.5:2b      # needs Ollama, slow without a GPU
```

`eval agents` uses the models chosen in Settings, or one given with `--model ollama/qwen3.5:2b`. It
works on a temporary copy of your data with a made-up learner, waits between requests and stops at
`--max-requests`, so it fits in a free tier.

## What the agent tests changed

The cases are in [agent_cases.yaml](../languages/es/agent_cases.yaml). The answers to the tool
questions were checked by calling the tools by hand first.

| Test with Gemini 3.5 Flash-Lite | Result |
|---|---|
| [Grading](reports/grading-es.md) 24 translations | 24 right |
| Finding 4 planted mistakes in one text, and none in another | 4 found, none invented |
| [Answering](reports/tools-es.md) 8 multi-step questions with the MCP tools | 8 right, using all 8 tools |
| [Making](reports/exercises-es.md) 3 exercises with all the agents | 2 written by the agents, 1 from a backup while Gemini was overloaded |

- **Fewer round trips.** In a first run of five questions, the model was always right but took 19
  requests. It fetched the profile every time, only to learn the language code, and looked up CEFR
  levels that the results left out. Now the server's instructions name the languages, results
  include the level, and the model is told to look things up together. The same five questions
  took 12 requests, with one run of each.
- **Weak spots come first.** The Learning agent skipped the learner's weakest topic, because its
  instructions also told it to avoid what was just practised. After that was cleared up, it chose
  the right one.
- **The checks and backups do their job.** Code rejected a draft that gave two answers away, and
  the agent fixed it. When Gemini was overloaded, the learner still got an exercise.
- **Unused tools were taken away.** Reading the code for this test showed that two agents had
  tools they never used. A test now checks for that. The Generation agent does use
  `coach_find_sentences` now, so it sees real sentences before it writes.
- **Grading may be too easy to tell models apart.** A perfect score on 24 answers leaves no room to
  see a better model. A 2B local model got 15 of 24 on a similar set, so it isn't trivial either.

## What the retrieval tests changed

Questions are written the way a learner would ask them. The development questions guided the
design. The held-out questions were written afterwards and never used to tune the search. When
first measured, hybrid search scored 87% on them. The numbers below are from after examples were
added to the grammar notes.

| Search | Held-out, in the top 5 | Development, in the top 5 |
|---|---|---|
| Vector only | 73% | 85% |
| Keyword only | 73% | 82% |
| **Hybrid** | **83%** | **87%** |

- **Words are searched separately from knowledge.** With both together, hybrid search found the
  right document in the top 5 for only 48% of the development questions. Three thousand
  one-line word entries crowded out 68 real documents. Agents get a separate tool for words.
- **Pieces are at most 128 tokens,** because the embedding model silently ignores anything
  longer. A search matches a small piece but returns the whole document.
- **No reranker.** On 55 development questions, a small one raised the top 5 from 84% to 89%,
  about three questions. It also took 0.4 seconds per search on a laptop CPU and needed another
  80 MB download.
- **The multilingual embedding model stays.** A search-specific English model scored the same on
  those questions (82% against 84%) and is a quarter of the size, but it can't be relied on for
  questions in the language being learned.

With 30 to 60 questions, one question is worth 2 to 3 points, so small differences mean little.
The questions and the Spanish grammar notes were written together, which probably helps the score.
