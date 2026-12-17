"""Lessons made from a grammar note. languages/README.md promises that these styles work."""

import pytest

from coach.exercises.content import Task
from coach.exercises.ready_made import lesson_from_note


@pytest.mark.parametrize(
    ("example", "task"),
    [
        (
            '"Tengo hambre" is "I\'m hungry".',
            Task(prompt="Translate: I'm hungry", answers=["Tengo hambre"]),
        ),
        (
            '"Tengo hambre" means "I\'m hungry".',
            Task(prompt="Translate: I'm hungry", answers=["Tengo hambre"]),
        ),
        (
            'Say "Tengo hambre" (I\'m hungry).',
            Task(prompt="Translate: I'm hungry", answers=["Tengo hambre"]),
        ),
        (
            'Common mistake: ser, as in "soy en Madrid". The right form is "estoy en Madrid".',
            Task(prompt="Correct this: soy en Madrid", answers=["estoy en Madrid"]),
        ),
        (
            'Common mistake: as in "hablé" for "I will speak". The right form is "hablaré".',
            Task(prompt="Correct this: hablé", hint="I will speak", answers=["hablaré"]),
        ),
    ],
)
def test_every_style_of_example_becomes_a_task(example: str, task: Task):
    assert lesson_from_note(f"The rule.\n\n{example}") == ("The rule.", [task])


def test_a_lesson_is_short_and_never_asks_for_the_example_in_the_rule():
    examples = " ".join(f'"Palabra {n}" is "Word {n}".' for n in range(9))
    rule, tasks = lesson_from_note(f'Add -s, as in "gatos" (cats).\n\n{examples}')
    assert rule == 'Add -s, as in "gatos" (cats).'
    assert [task.answers for task in tasks] == [[f"Palabra {n}"] for n in range(5)]
