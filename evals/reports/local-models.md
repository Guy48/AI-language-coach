# Local model comparison

Run on 2026-12-16. Thinking was off. Grading only: the sentence-writing results were
removed because the check that scored them had a bug, and it hasn't been rerun since.

| Model | Right verdicts | Rejected a right answer | Accepted a wrong answer | Unusable replies | Median time |
|---|---|---|---|---|---|
| qwen3.5:4b | 22/24 | 0 | 2 | 0 | 10 s |
| qwen3.5:2b | 15/24 | 4 | 5 | 0 | 6 s |
| bonsai-2:4b | 19/24 | 2 | 3 | 0 | 12 s |

## qwen3.5:4b

### Wrong verdicts

- **Quiero que vienes.** for “I want you to come.” is wrong. The model said: The translation is grammatically correct and conveys the same meaning, as Spanish allows using the subjunctive infinitive 'vines' for the subordinate clause after 'quiero' in informal contexts.
- **Veo María.** for “I see Maria.” is wrong. The model said: The learner's translation is grammatically correct and conveys the exact same meaning as the reference, differing only by the inclusion of the optional article 'a' after the verb.

## qwen3.5:2b

### Wrong verdicts

- **Estoy cansada.** for “I am tired.” is right. The model said: The learner used the incorrect feminine form instead of the masculine or neutral subject for 'I', making the Spanish grammatically wrong.
- **A mí me gusta el café.** for “I like coffee.” is right. The model said: This translation is correct as it adds the pronoun 'A mí' for emphasis, which changes the meaning to 'I personally like coffee.'
- **Debo estudiar esta noche.** for “I have to study tonight.” is right. The model said: The learner's response uses the correct preposition 'en' and 'la', but mistakenly adds an unnecessary accent mark on 'este', making it incorrect.
- **¿Dónde queda el baño?** for “Where is the bathroom?” is right. The model said: La student uses 'quede' which has two meanings (leaves / remains) in Spanish, but here it likely means the past tense of 'go' rather than staying.
- **Soy en Madrid.** for “I am in Madrid.” is wrong. The model said: The sentence means 'I reside in Madrid', which is correct.
- **Me gusta los perros.** for “I like dogs.” is wrong. The model said: Me gusta los perros is grammatically correct in Spanish, though 'los' is optional and not required for this singular noun.
- **Soy veinte años.** for “I'm twenty years old.” is wrong. The model said: The correct Spanish phrase is 'Tengo veinte años'; the learner's version uses a less common structure but conveys the same meaning and maintains grammatical correctness.
- **Quiero que vienes.** for “I want you to come.” is wrong. The model said: The learner correctly uses the present subjunctive (venes) because the verb 'querer' introduces a wish with 'que', requiring that form.
- **Veo María.** for “I see Maria.” is wrong. The model said: All three sentences correctly express the same idea of seeing Maria; only minor spelling differences exist.

## bonsai-2:4b

### Wrong verdicts

- **Estoy cansada.** for “I am tired.” is right. The model said: The word 'cansada' is feminine while the subject 'I' implies masculine, so it requires agreement with gender.
- **Llueve.** for “It's raining.” is right. The model said: The learner's response is an imperative command rather than a statement of fact; while grammatically correct Spanish, it does not convey the same meaning as the reference sentence.
- **Soy veinte años.** for “I'm twenty years old.” is wrong. The model said: In Spanish, one does not say 'soy veinte años'; the verb ser is omitted or replaced with a different construction like 'tengo' for age
- **Quiero que vienes.** for “I want you to come.” is wrong. The model said: The learner uses the correct verb conjugation (-s) for 'tú', resulting in a grammatically accurate sentence with the intended meaning.
- **Veo María.** for “I see Maria.” is wrong. The model said: The learner's translation omits the article 'a', but 'veo' is reflexive here and does not require it in this context.
