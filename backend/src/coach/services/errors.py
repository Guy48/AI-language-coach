class NotFoundError(Exception):
    """The record doesn't exist. The message can be shown to the user."""


class NotReadyError(Exception):
    """It can't be done right now. The message says why, and can be shown to the user."""
