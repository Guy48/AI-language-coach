# Retrieval quality: Spanish

Run on 2026-12-16.

## Held-out questions (30)

| Search | Right document first | In the top 5 | Mean reciprocal rank | Time |
|---|---|---|---|---|
| vector | 53% | 73% | 0.64 | 18 ms |
| keyword | 57% | 73% | 0.64 | 3 ms |
| hybrid | 60% | 83% | 0.69 | 23 ms |

Missed by vector search:

- why is talking with other people good for my level (position 6)
- will I get more fluent if I tell the same story again (position 9)
- is it soy cansado or estoy cansado (position 7)
- difference between comí and comía (position 9)
- words that have irregular participles (position 17)
- two ways to translate for (position 11)
- people say that, one does this (position 7)
- the man who lives next door (position 11)

Missed by keyword search:

- why is talking with other people good for my level (position 11)
- I can't tell two similar sounds apart (position 11)
- will I get more fluent if I tell the same story again (not found)
- do colours change for feminine nouns (not found)
- how to say nobody and nothing (not found)
- what time does the train leave (not found)
- two ways to translate for (not found)
- the man who lives next door (not found)

Missed by hybrid search:

- will I get more fluent if I tell the same story again (position 17)
- do colours change for feminine nouns (position 8)
- what time does the train leave (position 15)
- two ways to translate for (not found)
- the man who lives next door (position 19)

## Development questions (60)

| Search | Right document first | In the top 5 | Mean reciprocal rank | Time |
|---|---|---|---|---|
| vector | 57% | 85% | 0.69 | 22 ms |
| keyword | 53% | 80% | 0.64 | 6 ms |
| hybrid | 77% | 87% | 0.81 | 20 ms |

Missed by vector search:

- is cramming the night before a good idea (not found)
- flashcards where I have to come up with the answer (position 12)
- why write my own sentences rather than pick from multiple choice (position 17)
- noticing what I can't say yet when I try to speak (not found)
- when do I say soy and when estoy (position 11)
- por o para (position 9)
- I've been studying here for three years (position 10)
- I want him to call me (position 15)
- queso (position 6)

Missed by keyword search:

- how do I stop forgetting words after a few weeks (not found)
- is cramming the night before a good idea (not found)
- flashcards where I have to come up with the answer (not found)
- benefits of chatting with a partner (position 13)
- what happens when two people sort out a misunderstanding (position 9)
- noticing what I can't say yet when I try to speak (position 15)
- should a teacher fix my mistakes (position 15)
- rewriting an essay I already wrote (not found)
- when do I say soy and when estoy (position 6)
- does the adjective go before or after the noun (position 13)
- telling someone not to do something (not found)
- I want him to call me (position 12)

Missed by hybrid search:

- how do I stop forgetting words after a few weeks (position 11)
- is cramming the night before a good idea (not found)
- flashcards where I have to come up with the answer (position 9)
- why write my own sentences rather than pick from multiple choice (position 14)
- noticing what I can't say yet when I try to speak (not found)
- rewriting an essay I already wrote (position 11)
- telling someone not to do something (position 14)
- I want him to call me (position 13)
