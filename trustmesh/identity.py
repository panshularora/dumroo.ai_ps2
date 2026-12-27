"""Who is speaking? Keys, IDs and signatures.

PyNaCl does all the cryptography. This file only decides which bytes are signed.
"""

import hashlib
import json
from pathlib import Path
from uuid import uuid4

from nacl.exceptions import BadSignatureError
from nacl.signing import SigningKey, VerifyKey

from trustmesh import clock


def public_key_of(key: SigningKey) -> str:
    """Return the half of the key that may be shared, as hex text."""
    return key.verify_key.encode().hex()


def agent_id_for(public_key: str) -> str:
    """Derive the ID from the key, so nobody can pick an ID or claim somebody else's."""
    return hashlib.sha256(bytes.fromhex(public_key)).hexdigest()[:16]


def canonical(payload: dict | list) -> bytes:
    """Write data in exactly one way, so that both sides sign and hash the same bytes."""
    text = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )
    return text.encode("utf-8")


def digest(payload: dict | list) -> str:
    """Return the SHA-256 fingerprint of some data."""
    return hashlib.sha256(canonical(payload)).hexdigest()


def sign(key: SigningKey, payload: dict) -> str:
    """Sign a payload and return the signature as hex text."""
    return key.sign(canonical(payload)).signature.hex()


def is_signed_by(public_key: str, payload: dict, signature: str) -> bool:
    """Say whether this exact payload was signed by the owner of this public key."""
    try:
        VerifyKey(bytes.fromhex(public_key)).verify(canonical(payload), bytes.fromhex(signature))
    except (BadSignatureError, ValueError):  # ValueError: not hex, or the wrong length
        return False
    return True


def seal(key: SigningKey, fields: dict) -> dict:
    """Add a one-time number, the time and a signature, so a message is provable and unique."""
    message = {**fields, "nonce": str(uuid4()), "ts": clock.now()}
    return {**message, "signature": sign(key, message)}


def make_envelope(key: SigningKey, action: str, body: dict) -> dict:
    """Wrap an action in the signed envelope that every message to the network needs."""
    agent_id = agent_id_for(public_key_of(key))
    return seal(key, {"agent_id": agent_id, "action": action, "body": body})


def load_or_create_key(path: Path) -> SigningKey:
    """Read a private key from its own file, or make a new one the first time."""
    if path.exists():
        return SigningKey(bytes.fromhex(path.read_text(encoding="utf-8")))
    key = SigningKey.generate()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch(mode=0o600)  # only this user may read it (Windows ignores this)
    path.write_text(key.encode().hex(), encoding="utf-8")
    return key
