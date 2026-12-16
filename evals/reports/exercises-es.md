# Exercises made by the agents: Spanish

Two runs on 2026-12-16, with 10 requests to gemini-3.5-flash-lite in all. 14,110 tokens in and 1,155 out.

- **In the first run, Gemini was overloaded for 2 of 6 requests,** and the backups took over. The
  Learning agent also passed over the learner's two weak topics, because its instructions said
  both to fix weak spots and to avoid what was just practised. They now say weak spots come first.
- **The second run made only the grammar practice again.** It chose the weakest topic. Code
  rejected the first draft for giving away two answers, and the Generation agent fixed it.

## Grammar practice, second run

**About:** por-para. **Why, for the learner:** Since you have weak grammar with por and para, let us practice it again to help you master it.

| Agent | Step | What happened |
|---|---|---|
| learning | tool | `coach_get_profile` language=es |
| learning | tool | `coach_get_history` language=es, limit=10 |
| learning | tool | `coach_get_practice_words` language=es, limit=8 |
| learning | tool | `coach_list_grammar` language=es |
| learning | model | Choosing what to practise |
| learning | decision | Chose por-para: Since you have weak grammar with por and para, let us practice it again to help you master it. |
| retrieval | model | Choosing what to look up |
| retrieval | tool | `coach_get_grammar_point` language=es, key=por-para |
| retrieval | tool | `coach_search_knowledge` query=Explicit instruction grammar teaching effectiveness, collection=research |
| retrieval | tool | `coach_search_knowledge` collection=research, query=Active language production pushed output hypothesis |
| retrieval | tool | `coach_search_knowledge` query=Corrective feedback learning from mistakes second language acquisition, collection=research |
| retrieval | decision | Found 11 research passages and the note “Por and para” |
| generation | tool | `coach_find_sentences` word_id=172, limit=1 |
| generation | tool | `coach_find_sentences` word_id=1583, limit=1 |
| generation | tool | `coach_find_sentences` word_id=549, limit=1 |
| generation | tool | `coach_find_sentences` word_id=1539, limit=1 |
| generation | model | Writing the exercise |
| code | check | Rejected the exercise: The intro contains the answer to task 3. Use another example there. The intro contains the answer to task 4. Use another example there. |
| generation | model | Rewriting the exercise |
| code | check | The exercise passed every check |

The exercise:

> Use para when looking ahead to a purpose, destination, or deadline, or when you could say in order to. Use por for cause, exchange, means, duration, or when you could say because of. For example, use para in Estudiamos para aprobar el examen.

1. Translate: We walk through the park. *(Caminamos por el parque)*
2. Translate: This gift is for you. *(Este regalo es para ti)*
3. Translate: I paid ten euros for the book. *(Pagué diez euros por el libro)*
4. Translate: I study to learn. *(Estudio para aprender)*

**Tip:** Explicit instruction with targeted practice significantly enhances second language development. (cites li-sun-2024)

## Read and understand, first run

**About:** introducing yourself. **Why, for the learner:** Today's theme is introducing yourself.

| Agent | Step | What happened |
|---|---|---|
| learning | tool | `coach_get_profile` language=es |
| learning | tool | `coach_get_history` language=es, limit=10 |
| learning | tool | `coach_get_practice_words` language=es, limit=8 |
| learning | model | Choosing what to practise |
| learning | backup | Chose by rule instead: Gemini: This model is currently experiencing high demand. Spikes in demand are usually temporary. Please try again later. |
| learning | decision | Chose introducing yourself: Today's theme is introducing yourself. |
| retrieval | model | Choosing what to look up |
| retrieval | tool | `coach_search_knowledge` query=comprehensible input extensive reading listening, collection=research |
| retrieval | decision | Found 5 research passages |
| generation | tool | `coach_find_sentences` word_id=172, limit=1 |
| generation | tool | `coach_find_sentences` word_id=1583, limit=1 |
| generation | tool | `coach_find_sentences` word_id=549, limit=1 |
| generation | tool | `coach_find_sentences` word_id=1539, limit=1 |
| generation | model | Writing the exercise |
| code | check | The exercise passed every check |

The exercise:

> Hola, me llamo Carlos. Vivo en una ciudad muy especial. Me gusta mucho la música y tocar la guitarra cada tarde. Hoy quiero descubrir nuevos lugares aunque caiga un poco de lluvia. Trabajo como abogado, pero en mi tiempo libre disfruto comiendo un buen queso con mis amigos. Siempre busco la seguridad de estar con personas alegres y nunca quiero perder la oportunidad de conocer gente nueva.

1. What is the speaker's name? *(Carlos)*
2. What does Carlos like to play? *(Guitar / The guitar)*
3. What is his profession? *(Lawyer / An abogado)*
4. What food does he enjoy eating with friends? *(Cheese / Queso)*

**Tip:** Extensive reading through meaningful texts supports second language learning by providing rich contextual input. (cites sangers-2025)

## Grammar practice, first run

**About:** comparisons. **Why, for the learner:** Let us try something fresh at your level and practice making comparisons.

| Agent | Step | What happened |
|---|---|---|
| learning | tool | `coach_get_profile` language=es |
| learning | tool | `coach_get_history` language=es, limit=10 |
| learning | tool | `coach_get_practice_words` language=es, limit=8 |
| learning | tool | `coach_list_grammar` language=es |
| learning | model | Choosing what to practise |
| learning | decision | Chose comparisons: Let us try something fresh at your level and practice making comparisons. |
| retrieval | model | Choosing what to look up |
| retrieval | tool | `coach_get_grammar_point` key=comparisons, language=es |
| retrieval | tool | `coach_search_knowledge` query=Explicit instruction, collection=research |
| retrieval | tool | `coach_search_knowledge` collection=research, query=Active language production pushed output |
| retrieval | tool | `coach_search_knowledge` query=Corrective feedback learning from mistakes, collection=research |
| retrieval | decision | Found 12 research passages and the note “Comparatives and superlatives” |
| generation | tool | `coach_find_sentences` word_id=172, limit=1 |
| generation | tool | `coach_find_sentences` word_id=1583, limit=1 |
| generation | tool | `coach_find_sentences` word_id=549, limit=1 |
| generation | tool | `coach_find_sentences` word_id=1539, limit=1 |
| generation | model | Writing the exercise |
| generation | backup | Couldn't write it: Gemini: This model is currently experiencing high demand. Spikes in demand are usually temporary. Please try again later. |
| code | backup | Used 3 ready-made examples instead |

The exercise:

> Use más que for "more than", menos que for "less than", and tan como for "as as": "Ana es más alta que Luis", "Este libro es tan bueno como el otro".

1. Translate: I have as many friends as you *(Tengo tantos amigos como tú)*
2. Translate: the biggest city in the world *(la ciudad más grande del mundo)*
3. Correct this: más bueno *(mejor)*

**Tip:**
