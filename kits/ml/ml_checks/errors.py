"""The error every check raises."""


class CheckFailed(AssertionError):
    """A check found the mistake it looks for. The message says what and where.

    Subclasses AssertionError so pytest reports it like a failed assert.
    """
