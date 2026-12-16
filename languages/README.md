# Adding a language

Each language is a folder named after its two or three letter code. The app offers every folder
that has a `language.yaml`. Nothing is downloaded until a learner picks the language and agrees.

1. Copy `es/language.yaml` to `<code>/language.yaml` and change the names and addresses. These
   sources use the same format for every language:
   - **Word frequencies:** [FrequencyWords](https://github.com/hermitdave/FrequencyWords), about
     60 languages, two-letter codes
   - **Dictionary:** [Kaikki](https://kaikki.org/dictionary/), under the language's English name
   - **Sentences and links:** [Tatoeba](https://tatoeba.org/en/downloads), three-letter codes
2. Write grammar notes in `<code>/grammar/`, one Markdown file per topic. Start each with its
   title and CEFR level, as the Spanish ones do. The file name becomes the topic's key. The app
   turns examples into exercises when no language model is available, so write at least three
   in these styles:
   - `"Tengo hambre" is "I'm hungry"` or `"Tengo hambre" (I'm hungry)`
   - `Common mistake: ... as in "soy en Madrid". The right form is "estoy en Madrid".` The
     starting test uses these too, so aim for at least four at each level. If the mistake would
     be right with another meaning, say which one: `as in "hablé" for "I will speak".`
3. Optionally, add `<code>/retrieval_cases.yaml` to measure search quality and
   `<code>/agent_cases.yaml` to test the agents. The Spanish ones show the format.
4. Run `uv run pytest` in `backend`, which checks every language folder.

The text splitter finds words by spaces and punctuation, so languages written without spaces,
such as Chinese, Japanese and Thai, would first need a splitter of their own in
`backend/src/coach/languages/importers.py`.
