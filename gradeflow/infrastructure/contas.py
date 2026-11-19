"""Gerência de contas pela linha de comando.

A senha é pedida no terminal (sem eco) e só o hash PBKDF2 é gravado, em
``data/login/credenciais.json``; os dados do usuário vão para
``data/usuarios/usuarios.json``.

Uso::

    python -m gradeflow.infrastructure.contas criar --perfil coordenacao \\
        --email coord@puc-rio.br --usuario coord
    python -m gradeflow.infrastructure.contas criar --email ana@puc-rio.br \\
        --usuario ana --curso cc
    python -m gradeflow.infrastructure.contas senha ana
    python -m gradeflow.infrastructure.contas listar
"""

import argparse
import getpass
import sys
from pathlib import Path

from gradeflow.domain.accounts import Role
from gradeflow.domain.shared import DomainError, ValidationError
from gradeflow.interfaces.api.container import Container, Settings


def _ask_password() -> str:
    password = getpass.getpass("Senha: ")
    if password != getpass.getpass("Confirme a senha: "):
        raise SystemExit("As senhas não conferem.")
    return password


def _fail(error: DomainError) -> None:
    lines = [str(error)]
    if isinstance(error, ValidationError):
        lines += [f"  {field}: {msg}"
                  for field, msg in (error.details or {}).items()]
    raise SystemExit("\n".join(lines))


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Gerencia contas.")
    parser.add_argument("--db", type=Path,
                        default=Path("data/gradeflow.json"))
    sub = parser.add_subparsers(dest="cmd", required=True)

    create = sub.add_parser("criar", help="cria uma conta")
    create.add_argument("--perfil", choices=[r.value for r in Role],
                        default=Role.ALUNO.value)
    create.add_argument("--email", required=True)
    create.add_argument("--usuario", required=True)
    create.add_argument("--curso", default="",
                        help="id do curso (obrigatório para aluno)")

    reset = sub.add_parser("senha", help="redefine a senha de uma conta")
    reset.add_argument("login", help="usuário ou e-mail")

    sub.add_parser("listar", help="lista as contas (sem as senhas)")
    args = parser.parse_args(argv)

    container = Container(Settings(db_path=args.db))
    accounts = container.accounts
    try:
        if args.cmd == "criar":
            user = accounts.create_account(
                args.email, args.usuario, _ask_password(),
                Role(args.perfil), args.curso)
            print(f"Conta criada: {user.username} ({user.role.value}, "
                  f"id {user.id}).")
        elif args.cmd == "senha":
            user = accounts.change_password(args.login, _ask_password())
            print(f"Senha de {user.username} alterada; sessões abertas "
                  "foram encerradas.")
        else:
            for user in container.repos.users.list():
                courses = ", ".join(c.course_id for c in user.courses)
                print(f"{user.username:<20} {user.email:<35} "
                      f"{user.role.value:<12} {user.registration or '-':<8}"
                      f" {courses}")
    except DomainError as error:
        _fail(error)


if __name__ == "__main__":
    main(sys.argv[1:])
