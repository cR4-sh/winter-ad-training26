import json
import math
import secrets
import threading

import gmpy2

from config import (
    EVENT_OUTCOMES,
    MAX_METADATA_BYTES,
    MAX_PAYLOAD_BYTES,
    RSA_BITS,
    RSA_E,
    RSA_KEY_PATH,
    STORAGE_DIR,
)

PRIME_COUNT = 6
PRIME_BITS = RSA_BITS // PRIME_COUNT
PRIME_TOP_BITS = 4
PRIME_TOP_MASK = ((1 << PRIME_TOP_BITS) - 1) << (PRIME_BITS - PRIME_TOP_BITS)
PRIMALITY_ROUNDS = 10

_key_lock = threading.Lock()
_cached_keypair: dict[str, int] | None = None


def _search_prime() -> int:
    while True:
        candidate = secrets.randbits(PRIME_BITS) | PRIME_TOP_MASK
        candidate = (candidate // 6) * 6 + 5
        if candidate.bit_length() != PRIME_BITS:
            continue
        if gmpy2.is_prime(candidate, PRIMALITY_ROUNDS):
            return int(candidate)


def _generate_keypair() -> dict[str, int]:
    while True:
        primes: list[int] = []
        while len(primes) < PRIME_COUNT:
            prime = _search_prime()
            if prime not in primes:
                primes.append(prime)
        modulus = math.prod(primes)
        if modulus.bit_length() != RSA_BITS:
            continue
        phi = math.prod(prime - 1 for prime in primes)
        return {
            "N": modulus,
            "e": RSA_E,
            "d": pow(RSA_E, -1, phi),
        }


def _write_keypair(keypair: dict[str, int]) -> None:
    STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    temporary_path = RSA_KEY_PATH.with_suffix(".tmp")
    temporary_path.write_text(
        json.dumps(keypair, ensure_ascii=False),
        encoding="utf-8",
    )
    temporary_path.replace(RSA_KEY_PATH)


def _read_keypair() -> dict[str, int]:
    data = json.loads(RSA_KEY_PATH.read_text(encoding="utf-8"))
    return {"N": int(data["N"]), "e": int(data["e"]), "d": int(data["d"])}


def load_keypair() -> dict[str, int]:
    global _cached_keypair
    with _key_lock:
        if _cached_keypair is not None:
            return _cached_keypair
        if RSA_KEY_PATH.exists():
            keypair = _read_keypair()
        else:
            keypair = _generate_keypair()
            _write_keypair(keypair)
        _cached_keypair = keypair
        return keypair


def _build_payload(outcome: str, metadata: str) -> bytes:
    if outcome not in EVENT_OUTCOMES:
        raise ValueError("Исход события должен быть YES или NO")
    if len(metadata.encode("utf-8")) > MAX_METADATA_BYTES:
        raise ValueError(f"Метаданные не должны превышать {MAX_METADATA_BYTES} байт UTF-8")
    payload = json.dumps(
        {"outcome": outcome, "meta": metadata},
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    if len(payload) > MAX_PAYLOAD_BYTES:
        raise ValueError(f"Слишком большой payload: максимум {MAX_PAYLOAD_BYTES} байт")
    return payload


def encrypt_payload(outcome: str, metadata: str) -> str:
    payload = _build_payload(outcome, metadata)
    keypair = load_keypair()
    commitment = pow(int.from_bytes(payload, "big"), keypair["e"], keypair["N"])
    return hex(commitment)


def decrypt_payload(meta_c: str) -> dict[str, str]:
    keypair = load_keypair()
    try:
        commitment = int(meta_c, 16)
    except (TypeError, ValueError) as exc:
        raise ValueError("Некорректный коммитмент события") from exc
    modulus = keypair["N"]
    if not 0 < commitment < modulus:
        raise ValueError("Некорректный коммитмент события")
    message = pow(commitment, keypair["d"], modulus)
    size = (modulus.bit_length() + 7) // 8
    raw_payload = message.to_bytes(size, "big").lstrip(b"\x00")
    try:
        data = json.loads(raw_payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Не удалось расшифровать метаданные события") from exc
    outcome = data.get("outcome")
    metadata = data.get("meta")
    if outcome not in EVENT_OUTCOMES or not isinstance(metadata, str):
        raise ValueError("Повреждённые метаданные события")
    return {"outcome": outcome, "meta": metadata}


def public_commitment(meta_c: str) -> dict[str, str]:
    keypair = load_keypair()
    return {
        "c": meta_c,
        "n": hex(keypair["N"]),
        "e": str(keypair["e"]),
    }
