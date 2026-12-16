# Evaluations

Each report in `reports/` comes from a command, so you can reproduce it:

```powershell
cd backend
uv run coach eval retrieval                    # needs Spanish installed, uses no language model
uv run coach eval local-models qwen3.5:2b      # needs Ollama, slow without a GPU
```

## What the retrieval tests changed

Questions are written the way a learner would ask them. The development questions guided the
design. The held-out questions were written afterwards and never used to tune the search. When
first measured, hybrid search scored 87% on them. The numbers below are from after examples were
added to the grammar notes.

| Search | Held-out, in the top 5 | Development, in the top 5 |
|---|---|---|
| Vector only | 73% | 85% |
| Keyword only | 73% | 80% |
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
The same author wrote the questions and the Spanish grammar notes, which probably helps the score.
