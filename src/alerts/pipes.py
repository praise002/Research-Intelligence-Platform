import hashlib


def address_key(url: str) -> str:
    """A source's address in a fixed length: any length fits the table's key."""
    return hashlib.sha256(url.encode()).hexdigest()
