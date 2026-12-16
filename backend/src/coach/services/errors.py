class NotFoundError(Exception):
    """The requested record doesn't exist. The message is safe to show to the user."""


class NotReadyError(Exception):
    """Something must be installed first. The message says what, and is safe to show."""
