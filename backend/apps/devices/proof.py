"""Proof that a request comes from the device that holds a registered key.

The browser keeps an ECDSA P-256 private key as a non-extractable Web Crypto key. It sends the
public key (base64 SPKI DER) at enrolment and later signs server challenges. Signatures are in
the Web Crypto format (raw r||s, 64 bytes, base64). A stolen password or session alone cannot
produce this signature.
"""

from __future__ import annotations

import base64
import binascii

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature


class BadKey(ValueError):
    pass


def _b64(value: str) -> bytes:
    try:
        text = value.strip().replace("-", "+").replace("_", "/")
        return base64.b64decode(text + "=" * (-len(text) % 4), validate=True)
    except (binascii.Error, ValueError, AttributeError) as exc:
        raise BadKey("Not valid base64.") from exc


def load_public_key(public_key_b64: str) -> ec.EllipticCurvePublicKey:
    try:
        key = serialization.load_der_public_key(_b64(public_key_b64))
    except (ValueError, TypeError) as exc:
        raise BadKey("Not a valid public key.") from exc
    if not isinstance(key, ec.EllipticCurvePublicKey) or key.curve.name != "secp256r1":
        raise BadKey("The key must be an ECDSA P-256 public key.")
    return key


def verify(public_key_b64: str, message: bytes, signature_b64: str) -> bool:
    try:
        key = load_public_key(public_key_b64)
        raw = _b64(signature_b64)
    except BadKey:
        return False
    if len(raw) != 64:
        return False
    der = encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big"))
    try:
        key.verify(der, message, ec.ECDSA(hashes.SHA256()))
    except InvalidSignature:
        return False
    return True


def checkin_message(device_id, nonce: str) -> bytes:
    return f"tcos-device-proof:{device_id}:{nonce}".encode()


def enrol_message(code: str) -> bytes:
    return f"tcos-device-enrol:{code}".encode()
