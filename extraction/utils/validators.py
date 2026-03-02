"""Input validation helpers."""
import re
import uuid


def is_valid_uuid(value: str) -> bool:
    try:
        uuid.UUID(str(value))
        return True
    except (ValueError, AttributeError):
        return False


def is_safe_string(value: str, max_length: int = 500) -> bool:
    if not value or len(value) > max_length:
        return False
    dangerous = [r"['\";\\]", r"\.\./", r"<[^>]+>", r"\$\{", r"0x[0-9a-fA-F]+"]
    return not any(re.search(p, value) for p in dangerous)


def validate_api_token(token: str) -> str:
    if not token or not isinstance(token, str):
        raise ValueError("api_token is required and must be a non-empty string.")
    token = token.strip()
    if len(token) < 8:
        raise ValueError("api_token must be at least 8 characters long.")
    if len(token) > 512:
        raise ValueError("api_token must not exceed 512 characters.")
    return token
