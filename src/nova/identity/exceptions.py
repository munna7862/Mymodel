"""Identity Engine Exception Hierarchy."""


class IdentityError(Exception):
    """Base exception for all identity-related failures."""

    pass


class IdentityLoadError(IdentityError):
    """Raised when identity configuration file cannot be found or read."""

    pass


class IdentityValidationError(IdentityError):
    """Raised when identity configuration data fails schema validation rules."""

    pass


class IdentityImmutableError(IdentityError):
    """Raised when an unauthorized mutation is attempted on core identity."""

    pass
