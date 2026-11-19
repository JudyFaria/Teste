"""Portas de serviços técnicos usados pelos casos de uso."""

from abc import ABC, abstractmethod
from datetime import datetime


class PasswordHasher(ABC):
    @abstractmethod
    def hash(self, password: str) -> str: ...

    @abstractmethod
    def verify(self, password: str, hashed: str) -> bool: ...


class SpreadsheetReader(ABC):
    """Lê o conteúdo de uma planilha como texto, sem executá-la."""

    @abstractmethod
    def cell_values(self, content: bytes) -> list[str]: ...


class Clock(ABC):
    @abstractmethod
    def now(self) -> datetime: ...


class SystemClock(Clock):
    def now(self) -> datetime:
        return datetime.now().astimezone()
