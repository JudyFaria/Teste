"""Banco de dados local em arquivo JSON.

Cada coleção é um dicionário ``id -> documento``. As escritas acontecem em
transações: a mais externa grava o arquivo de forma atômica (arquivo
temporário + ``os.replace``) e, se houver exceção, desfaz as alterações em
memória.
"""

import copy
import json
import os
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Optional


class JsonDatabase:
    def __init__(self, path: Optional[Path] = None) -> None:
        """``path=None`` cria um banco apenas em memória (testes)."""
        self.path = Path(path) if path else None
        self._lock = threading.RLock()
        self._depth = 0
        self._snapshot: Optional[dict] = None
        self.data: dict[str, dict[str, Any]] = {}
        if self.path and self.path.exists():
            with self.path.open(encoding="utf-8") as handle:
                self.data = json.load(handle)

    @property
    def is_empty(self) -> bool:
        return not any(self.data.values())

    def collection(self, name: str) -> dict[str, Any]:
        with self._lock:
            return self.data.setdefault(name, {})

    @contextmanager
    def transaction(self) -> Iterator["JsonDatabase"]:
        with self._lock:
            if self._depth == 0:
                self._snapshot = copy.deepcopy(self.data)
            self._depth += 1
            try:
                yield self
            except BaseException:
                self._depth -= 1
                if self._depth == 0:
                    self.data = self._snapshot
                    self._snapshot = None
                raise
            self._depth -= 1
            if self._depth == 0:
                self._snapshot = None
                self._flush()

    def _flush(self) -> None:
        if not self.path:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(self.data, handle, ensure_ascii=False, indent=1)
            os.replace(tmp, self.path)
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise
