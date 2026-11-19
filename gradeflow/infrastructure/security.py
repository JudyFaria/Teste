"""Hash de senhas com salt (RNF-08)."""

import base64
import hashlib
import hmac
import secrets

from gradeflow.application.ports import PasswordHasher

ALGORITHM = "pbkdf2_sha256"
ITERATIONS = 240_000


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


class Pbkdf2PasswordHasher(PasswordHasher):
    def __init__(self, iterations: int = ITERATIONS) -> None:
        self.iterations = iterations

    def hash(self, password: str) -> str:
        salt = secrets.token_bytes(16)
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt,
                                     self.iterations)
        return f"{ALGORITHM}${self.iterations}${_b64(salt)}${_b64(digest)}"

    def verify(self, password: str, hashed: str) -> bool:
        try:
            algorithm, iterations, salt, digest = hashed.split("$")
        except (ValueError, AttributeError):
            return False
        if algorithm != ALGORITHM:
            return False
        candidate = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), base64.b64decode(salt),
            int(iterations))
        return hmac.compare_digest(_b64(candidate), digest)
