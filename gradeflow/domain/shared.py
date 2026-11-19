"""Elementos compartilhados entre os contextos do domínio."""

import uuid
from typing import Any, Optional


class DomainError(Exception):
    """Violação de regra de negócio, com mensagem em linguagem do aluno."""

    def __init__(
        self,
        message: str,
        code: str = "regra_violada",
        details: Optional[dict[str, Any]] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.details = details or {}


class ValidationError(DomainError):
    """Dados de entrada inválidos."""

    def __init__(self, message: str, details=None) -> None:
        super().__init__(message, "dados_invalidos", details)


class NotFoundError(DomainError):
    """Recurso inexistente (ou invisível para o usuário)."""

    def __init__(self, message: str) -> None:
        super().__init__(message, "nao_encontrado")


class AuthenticationError(DomainError):
    """Credenciais ausentes ou inválidas."""

    def __init__(self, message: str = "Faça login para continuar.") -> None:
        super().__init__(message, "nao_autenticado")


class PermissionDenied(DomainError):
    """Usuário autenticado sem permissão para a operação (RNF-09)."""

    def __init__(self, message: str = "Acesso não permitido.") -> None:
        super().__init__(message, "acesso_negado")


class ConfirmationRequired(DomainError):
    """A operação tem efeitos que exigem confirmação explícita."""

    def __init__(self, message: str, details=None) -> None:
        super().__init__(message, "confirmacao_necessaria", details)


def new_id() -> str:
    """Gera um identificador único."""
    return uuid.uuid4().hex


def period_label(period: int) -> str:
    """Rótulo de uma coluna do grafo: 'Período atual', 'Período +1'..."""
    return "Período atual" if period == 0 else f"Período +{period}"
