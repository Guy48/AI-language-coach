# Retrieval quality: Spanish

Run on 2026-12-16.

## Held-out questions (30)

| Search | Right document first | In the top 5 | Mean reciprocal rank | Time |
|---|---|---|---|---|
| vector | 53% | 73% | 0.64 | 15 ms |
| keyword | 50% | 70% | 0.60 | 2 ms |
| hybrid | 57% | 87% | 0.68 | 16 ms |

Missed by vector search:

- why is talking with other people good for my level (position 6)
- will I get more fluent if I tell the same story again (position 9)
- is it soy cansado or estoy cansado (position 6)
- difference between comí and comía (position 9)
- words that have irregular participles (position 16)
- two ways to translate for (position 15)
- people say that, one does this (position 8)
- the man who lives next door (position 10)

Missed by keyword search:

- why is talking with other people good for my level (position 14)
- I can't tell two similar sounds apart (position 12)
- will I get more fluent if I tell the same story again (not found)
- do colours change for feminine nouns (not found)
- how to say nobody and nothing (not found)
- what time does the train leave (position 18)
- two ways to translate for (not found)
- asking politely for something in a restaurant (position 6)
- the man who lives next door (not found)

Missed by hybrid search:

- will I get more fluent if I tell the same story again (position 18)
- how to say nobody and nothing (position 11)
- two ways to translate for (not found)
- the man who lives next door (not found)

## Development questions (60)

| Search | Right document first | In the top 5 | Mean reciprocal rank | Time |
|---|---|---|---|---|
| vector | 57% | 85% | 0.68 | 14 ms |
| keyword | 52% | 78% | 0.62 | 2 ms |
| hybrid | 72% | 85% | 0.78 | 16 ms |

Missed by vector search:

- is cramming the night before a good idea (not found)
- flashcards where I have to come up with the answer (position 12)
- why write my own sentences rather than pick from multiple choice (position 17)
- noticing what I can't say yet when I try to speak (not found)
- when do I say soy and when estoy (position 10)
- por o para (position 12)
- I've been studying here for three years (position 9)
- I want him to call me (position 17)
- queso (position 6)

Missed by keyword search:

- how do I stop forgetting words after a few weeks (not found)
- is cramming the night before a good idea (not found)
- flashcards where I have to come up with the answer (position 16)
- benefits of chatting with a partner (position 17)
- what happens when two people sort out a misunderstanding (position 14)
- noticing what I can't say yet when I try to speak (position 15)
- should a teacher fix my mistakes (position 19)
- rewriting an essay I already wrote (not found)
- when do I say soy and when estoy (position 6)
- does the adjective go before or after the noun (position 12)
- have you ever been to Mexico (not found)
- telling someone not to do something (not found)
- I want him to call me (position 10)

Missed by hybrid search:

- how do I stop forgetting words after a few weeks (position 10)
- is cramming the night before a good idea (not found)
- benefits of chatting with a partner (position 6)
- why write my own sentences rather than pick from multiple choice (position 15)
- noticing what I can't say yet when I try to speak (position 16)
- rewriting an essay I already wrote (position 13)
- have you ever been to Mexico (position 12)
- telling someone not to do something (position 14)
- I want him to call me (position 13)
