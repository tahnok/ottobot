"""The hash that identifies a packet on the mesh.

It covers a packet's payload — the same hash the MeshCore firmware uses to
deduplicate floods. The path is not hashed, so every relayed copy of a
message has the same hash no matter which repeaters it came through.
"""

from __future__ import annotations

import hashlib

# MeshCore keeps the first 8 bytes of the SHA-256 digest.
PACKET_HASH_SIZE = 8

# TRACE packets also hash their path length, which the other types don't.
PAYLOAD_TYPE_TRACE = 9


def packet_hash(payload_type: int, payload: bytes) -> str:
    """A packet's hex hash: SHA-256(payload_type byte + payload)[:8].

    *payload* is the packet body after the header, transport codes and
    path. TRACE packets hash differently and aren't supported.
    """
    if payload_type == PAYLOAD_TYPE_TRACE:
        raise ValueError("TRACE packet hashes also cover the path length")
    digest = hashlib.sha256(bytes([payload_type]) + payload).digest()
    return digest[:PACKET_HASH_SIZE].hex()
