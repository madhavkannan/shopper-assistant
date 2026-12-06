"""Anonymised shopper IDs: a salted hash of the session ID. No raw personal data is stored."""
import hashlib

from config import SHOPPER_ID_SALT


def shopper_hash(session_id: str) -> str:
    return hashlib.sha256(f"{SHOPPER_ID_SALT}:{session_id}".encode()).hexdigest()[:16]
