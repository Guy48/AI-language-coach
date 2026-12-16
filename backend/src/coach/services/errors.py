class NotFoundError(Exception):
    """The requested record doesn't exist. The message is safe to show to the user."""


class NotReadyError(Exception):
    """Something must be installed first. The message says what, and is safe to show."""


class AlreadyAnsweredError(Exception):
    """Counting the same answers twice would spoil the review schedule."""


class WrongAnswerCountError(Exception):
    """The answers don't line up with the tasks. The message is safe to show."""
