"""Domain errors. Callers can still catch ``RuntimeError`` or ``ValueError``."""


class UnoescError(Exception):
    """Base error for the portal and Moodle clients."""


class LoginFailed(UnoescError, RuntimeError):
    """The portal rejected the credentials or did not issue an SSO link."""


class SessionExpired(UnoescError, RuntimeError):
    """The saved session is no longer accepted."""


class NotFound(UnoescError, ValueError):
    """A discipline, section, activity, or question was not found."""


class ParseError(UnoescError, RuntimeError):
    """A page came back without the field this client needs."""
