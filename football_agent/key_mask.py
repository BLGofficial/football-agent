"""One masking rule for every response that mentions a provider key."""


def mask_key(key: str) -> str:
    """Show only the last 4 characters, enough to tell keys apart without leaking a prefix.

    Keys of 8 characters or fewer are hidden completely: 4 visible characters would be half the secret.
    """
    key = key or ""
    return f"…{key[-4:]}" if len(key) > 8 else "****"
