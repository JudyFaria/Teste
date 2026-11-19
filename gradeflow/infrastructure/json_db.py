"""Banco de dados local em arquivos JSON.

Cada coleção é um dicionário ``id -> documento``, e cada uma tem um lugar:

- ``data/login/``: credenciais (e-mail, usuário, hash da senha) e sessões,
  um arquivo por coleção (``files``);
- ``data/usuarios/<id>.json``: tudo o que pertence a um usuário — perfil,
  planejamento, "falta cursar", planejamentos salvos e matrículas
  (``partitions``: coleção -> campo com o id do dono);
- ``data/gradeflow.json``: o restante (a oferta de turmas);
- coleções ``volatile`` ficam só em memória: o catálogo (cursos, grades,
  disciplinas) é lido dos arquivos dos scrapers a cada inicialização, então
  não é copiado para o banco.

As escritas acontecem em transações: a mais externa grava, de forma atômica
(arquivo temporário + ``os.replace``), só os arquivos alterados e, se houver
exceção, desfaz as alterações em memória.
"""

import copy
import json
import os
import re
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable, Iterator, Mapping, Optional

LOGIN_DIR = "login"
USERS_DIR = "usuarios"
LEGACY_USERS_FILE = "usuarios.json"  # formato antigo: todos num arquivo

# coleção -> campo com o id do usuário dono do documento
USER_PARTITIONS = {
    "users": "id",
    "plans": "student_id",
    "falta_cursar": "student_id",
    "saved_plans": "student_id",
    "enrollments": "student_id",
}
OWNER_RE = re.compile(r"^[A-Za-z0-9_-][A-Za-z0-9_.-]*$")


def account_files(data_dir: Path) -> dict[str, Path]:
    """Arquivo de cada coleção de login, dentro de ``data_dir``."""
    return {
        "credentials": data_dir / LOGIN_DIR / "credenciais.json",
        "sessions": data_dir / LOGIN_DIR / "sessoes.json",
    }


def _read(path: Path) -> dict:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def _write_atomic(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # mkstemp cria o arquivo com permissão 0600 (só o dono lê).
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


class JsonDatabase:
    def __init__(self, path: Optional[Path] = None,
                 files: Optional[Mapping[str, Path]] = None,
                 partition_dir: Optional[Path] = None,
                 partitions: Optional[Mapping[str, str]] = None,
                 volatile: Iterable[str] = ()) -> None:
        """``path=None`` cria um banco apenas em memória (testes).

        Sem ``files``/``partition_dir``, usa ``data/login`` e
        ``data/usuarios`` na pasta do arquivo principal.
        """
        self.path = Path(path) if path else None
        data_dir = self.path.parent if self.path else Path(".")
        self.files = {n: Path(p) for n, p in (
            account_files(data_dir) if files is None else files).items()}
        self.partition_dir = Path(partition_dir or data_dir / USERS_DIR)
        self.partitions = dict(USER_PARTITIONS if partitions is None
                               else partitions)
        self.volatile = set(volatile)
        self._lock = threading.RLock()
        self._depth = 0
        self._snapshot: Optional[dict] = None
        self._dirty: set[Optional[Path]] = set()
        self._dirty_owners: set[str] = set()
        self._drop_legacy = False
        self.data: dict[str, dict[str, Any]] = {}
        if self.path:
            self._load()

    # ------------------------------------------------------------ leitura
    def _load(self) -> None:
        if self.path.exists():
            self.data = _read(self.path)
        for name in self.volatile & set(self.data):
            # banco antigo com o catálogo copiado: sai do arquivo principal
            del self.data[name]
            self._dirty.add(self.path)
        for name, file in self.files.items():
            if file.exists():
                self.data[name] = _read(file)
            elif name in self.data:
                self._dirty.update({self.path, file})
        for name, field in self.partitions.items():
            if name in self.data:  # formato antigo: no arquivo principal
                self._dirty.add(self.path)
                self._dirty_owners.update(
                    d[field] for d in self.data[name].values())
        legacy = self.partition_dir / LEGACY_USERS_FILE
        if legacy.exists():
            users = _read(legacy)
            self.data.setdefault("users", {}).update(users)
            self._dirty_owners.update(users)
            self._drop_legacy = True
        if self.partition_dir.is_dir():
            for file in sorted(self.partition_dir.glob("*.json")):
                if file.name == LEGACY_USERS_FILE:
                    continue
                for name, docs in _read(file).items():
                    if name in self.partitions:
                        self.data.setdefault(name, {}).update(docs)

    # ------------------------------------------------------------ acesso
    @property
    def is_empty(self) -> bool:
        return not any(self.data.values())

    def collection(self, name: str) -> dict[str, Any]:
        with self._lock:
            return self.data.setdefault(name, {})

    def save_pending(self) -> None:
        """Grava o que a carga deixou pendente (migração de formato)."""
        if self._dirty or self._dirty_owners or self._drop_legacy:
            with self.transaction():
                pass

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
                snapshot, self._snapshot = self._snapshot, None
                self._flush(snapshot)

    # ------------------------------------------------------------ escrita
    def _changes(self, snapshot: dict) -> tuple[set, set]:
        files: set[Optional[Path]] = set()
        owners: set[str] = set()
        for name in set(snapshot) | set(self.data):
            old, new = snapshot.get(name, {}), self.data.get(name, {})
            if old == new or name in self.volatile:
                continue
            if name in self.files:
                files.add(self.files[name])
            elif name in self.partitions:
                field = self.partitions[name]
                for key in set(old) | set(new):
                    if old.get(key) != new.get(key):
                        owners.update(d[field] for d in (old.get(key),
                                                         new.get(key)) if d)
            else:
                files.add(self.path)
        return files, owners

    def _owner_file(self, owner: str) -> Path:
        if not OWNER_RE.match(owner or ""):
            raise ValueError(f"id de usuário inválido: {owner!r}")
        return self.partition_dir / f"{owner}.json"

    def _owner_docs(self, owner: str) -> dict:
        payload = {}
        for name, field in self.partitions.items():
            docs = {k: d for k, d in self.data.get(name, {}).items()
                    if d[field] == owner}
            if docs:
                payload[name] = docs
        return payload

    def _flush(self, snapshot: dict) -> None:
        if not self.path:
            return
        files, owners = self._changes(snapshot)
        files |= self._dirty
        owners |= self._dirty_owners
        if self.path in files:
            skip = set(self.files) | set(self.partitions) | self.volatile
            _write_atomic(self.path, {n: d for n, d in self.data.items()
                                      if n not in skip})
        for name, file in self.files.items():
            if file in files:
                _write_atomic(file, self.data.get(name, {}))
        for owner in owners:
            target = self._owner_file(owner)
            payload = self._owner_docs(owner)
            if payload:
                _write_atomic(target, payload)
            elif target.exists():
                target.unlink()
        if self._drop_legacy:
            (self.partition_dir / LEGACY_USERS_FILE).unlink(missing_ok=True)
        self._dirty.clear()
        self._dirty_owners.clear()
        self._drop_legacy = False
