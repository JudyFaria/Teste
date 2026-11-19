# GradeFlow

Aplicação web para o aluno planejar os períodos que faltam cursar (grafo de
disciplinas com pré e co-requisitos) e se matricular em turmas; e para a
coordenação controlar a oferta de turmas. Implementa o SRS
`GradeFlow_SRS.pdf` (v1.1).

**Stack:** Python 3.11+ · FastAPI · HTML/CSS/JS puro (sem framework) ·
banco local em JSON · pytest · flake8 (PEP 8).

## Como executar

```bash
pip install -r requirements-dev.txt
uvicorn gradeflow.interfaces.api.app:app --reload
# abra http://127.0.0.1:8000
```

### Onde ficam os dados

| Caminho                        | Conteúdo                                                        |
|--------------------------------|-----------------------------------------------------------------|
| `data/grade_<curso>.json`      | grade de cada curso (fonte, gerada pelo scraper)                |
| `data/dados_materias.json`     | disciplinas: nome, créditos, ementa, requisitos (fonte)         |
| `data/login/credenciais.json`  | e-mail, usuário e hash da senha (PBKDF2-SHA256 com salt)        |
| `data/login/sessoes.json`      | sessões abertas (só o hash SHA-256 do token)                    |
| `data/usuarios/<id>.json`      | tudo de um usuário: perfil, cursos, planejamento (matérias por período), "falta cursar", planejamentos salvos e matrículas |
| `data/oferta_disciplinas/<DEP>.csv` | oferta de turmas, um arquivo por departamento (fonte; a coordenação grava aqui) |
| `data/gradeflow.json`          | status de turma (e a oferta, no modo `demo`)                    |

O catálogo (cursos, grades e disciplinas) não é copiado para o banco: a
cada inicialização ele é lido direto de `grade_*.json` e
`dados_materias.json`. São esses os cursos da lista do cadastro e do
seletor da página principal. Para incluir um curso, rode o scraper dele e
reinicie o servidor; se a grade de um curso mudar de ano, os alunos dele
passam para a nova e só o planejamento desse curso é recriado.

Os dados de cada usuário persistem entre sessões: ao entrar de novo, o
planejamento, os salvos e as matrículas estão como foram deixados.
`data/login/` e `data/usuarios/` são ignorados pelo git.

Para usar os dados ilustrativos do SRS em vez dos reais, inicie com
`GRADEFLOW_BOOTSTRAP=demo` (contas `aluno`/`aluno123` e
`coordenacao`/`coord123`; os testes usam esse modo).

Para recriar o banco de exemplo: `python -m gradeflow.infrastructure.seed --reset`
(apaga também as contas).

### Contas

A senha em texto nunca é gravada. Alunos se cadastram pela tela de
cadastro; para criar contas pelo terminal (inclusive de coordenação):

```bash
python -m gradeflow.infrastructure.contas criar --perfil coordenacao \
    --email coord@puc-rio.br --usuario coord          # pede a senha
python -m gradeflow.infrastructure.contas criar --email ana@puc-rio.br \
    --usuario ana --curso cc                          # aluno
python -m gradeflow.infrastructure.contas senha ana   # redefine a senha
python -m gradeflow.infrastructure.contas listar
```

Redefinir a senha encerra as sessões abertas da conta. Bancos antigos (com
os usuários dentro de `gradeflow.json`) são migrados automaticamente na
inicialização.
Para uma planilha de teste do "falta cursar", qualquer `.xlsx` com códigos de
disciplina (ex.: `MAT1163`, `INF1021`) em qualquer célula serve.

### Dados reais da PUC-Rio

Os scrapers em `scrapers/` gravam em `data/` (rode da raiz do projeto;
precisam de `requests` e `beautifulsoup4`):

```bash
python scrapers/grade_curso.py ciencia_computacao   # grade do curso
python scrapers/info_disciplina.py                  # requisitos/ementas (lento)
# reinicie o servidor: o curso é lido sozinho
```

Para conferir a carga e ver os avisos: `python -m gradeflow.infrastructure.import_puc`.

### Oferta de turmas

A oferta fica em `data/oferta_disciplinas/<DEP>.csv` (`DEP` = departamento
que oferece a turma), uma linha por horário de cada turma, com as colunas de
`turmas_horarios.csv` (`periodo` `20261` = período `2026.1`; vários
professores separados por `|`). Os arquivos são lidos ao iniciar; turmas
criadas ou editadas na tela da coordenação são gravadas no arquivo do
departamento. Na tela, as turmas podem ser filtradas por nome/código,
departamentos (vários) e dia da semana.

Para regerar a pasta a partir de um CSV único (elimina linhas repetidas e
cria turma provisória `3WA` para as disciplinas de `lista_materias.json`
sem turma):

```bash
python -m gradeflow.infrastructure.oferta_csv dividir data/turmas_horarios.csv \
    --lista data/lista_materias.json
```

O período de matrícula dos alunos é `GRADEFLOW_TERM` (padrão `2026.2`).

A carga lê as disciplinas (pré-requisitos OU de E, co-requisitos, ementa)
e a grade de cada curso; o id do curso vem do nome do arquivo
(`grade_ciencia_computacao.json` → `ciencia_computacao`). Requisitos que não
são disciplinas ("118 créditos", "nível 2") não são modelados.

### Variáveis de ambiente

| Variável                   | Padrão                | Uso                                      |
|----------------------------|-----------------------|------------------------------------------|
| `GRADEFLOW_DB`             | `data/gradeflow.json` | Caminho do banco JSON                    |
| `GRADEFLOW_TERM`           | `2026.2`              | Período letivo atual (catálogo/matrícula)|
| `GRADEFLOW_SECURE_COOKIES` | desligado             | Cookie de sessão só por HTTPS            |
| `GRADEFLOW_HTTPS_REDIRECT` | desligado             | Redireciona HTTP → HTTPS (RNF-10)        |
| `GRADEFLOW_BOOTSTRAP`      | `puc`                 | Carga inicial: `puc`, `demo` ou `none`   |

Em produção (RNF-10), rode atrás de HTTPS, por exemplo:
`uvicorn ... --ssl-keyfile key.pem --ssl-certfile cert.pem` com
`GRADEFLOW_SECURE_COOKIES=1 GRADEFLOW_HTTPS_REDIRECT=1`.

## Qualidade

```bash
pytest          # testes de domínio, aplicação e API
flake8          # estilo PEP 8 (config em setup.cfg)
```

## Arquitetura (Clean Architecture + DDD)

As dependências apontam sempre para dentro: `interfaces → application →
domain`; `infrastructure` implementa as portas definidas nas camadas
internas. O domínio não conhece FastAPI, JSON nem HTML (RNF-16).

```
gradeflow/
├── domain/                 # Entidades, objetos de valor, regras (puro Python)
│   ├── curriculum.py       # Curso, Grade, Período, Código curricular, Disciplina
│   ├── planning.py         # Agregado Plan + PlanningPolicy (RN-04, RN-06, RN-15)
│   ├── offering.py         # Turma, TimeSlot, choque de horário
│   ├── enrollment.py       # Matrícula + EnrollmentPolicy (RN-10)
│   ├── accounts.py         # Aluno/Coordenação, vínculo de cursos
│   ├── saved_plans.py      # Planejamentos salvos (RN-12)
│   ├── repositories.py     # Portas (interfaces) dos repositórios
│   └── shared.py           # Erros de domínio, ids
├── application/            # Casos de uso (orquestração, DTOs de saída)
│   ├── accounts.py         # UC01: cadastro, login, sessão, cursos
│   ├── planning.py         # UC02/UC03: grafo, optativas, eletivas, importação
│   ├── enrollment.py       # UC03: catálogo/micro-horário e matrícula
│   ├── saved_plans.py      # UC03: salvar/visualizar/restaurar
│   ├── offering.py         # UC04: oferta de turmas e demanda
│   └── ports.py            # Portas técnicas (hash, planilha, relógio)
├── infrastructure/         # Adaptadores
│   ├── json_db.py          # Banco JSON com transações e escrita atômica
│   ├── repositories.py     # Repositórios JSON
│   ├── mappers.py          # Entidade ↔ documento
│   ├── security.py         # PBKDF2-SHA256 com salt (RNF-08)
│   ├── xlsx_reader.py      # Leitura do .xlsx só como dado (RNF-11)
│   └── seed.py             # Dados de exemplo
└── interfaces/
    ├── api/                # FastAPI: app, container (composição), rotas
    └── web/static/         # SPA em HTML/CSS/JS puro
tests/
├── domain/                 # Regras isoladas
├── application/            # Casos de uso com banco em memória
└── api/                    # Ponta a ponta via HTTP
```

**Contextos delimitados:** Estrutura Curricular, Planejamento, Oferta,
Matrícula e Contas. O `Plan` é o agregado central: toda movimentação passa
pela `PlanningPolicy`, que valida por simulação antes de aplicar, de modo que
nenhuma posição inválida é aceita (RNF-15).

## Decisões de implementação

Pontos que o SRS deixa em aberto e como foram resolvidos:

- **Requisitos fora do planejamento contam como cursados.** Uma disciplina
  exigida como pré/co-requisito que não está no grafo é considerada já
  cursada (após importar o "falta cursar", é exatamente o que ele diz).
- **Pré-requisitos alternativos:** cada disciplina guarda grupos de
  pré-requisitos (OU de E), formato compatível com o scraper em `scrapers/`.
- **Alternativas de pré-requisito de outros currículos** (códigos antigos,
  outros cursos) são ignoradas: só vale a alternativa cujas disciplinas são
  da grade do aluno ou estão no planejamento. Sem isso, um código antigo
  ausente do planejamento contaria como cursado e liberaria o requisito.
- **Co-requisito:** pode ficar no mesmo período ou antes.
- **Movimentação também protege dependentes:** mover uma disciplina para
  depois de quem depende dela é recusado, com a mensagem explicando qual.
- **Limite de créditos (RN-06):** 30 créditos é o máximo permitido por período
  (o SRS pede "menos de 30"; ajustado para aceitar exatamente 30). Bloqueia a
  ação que leva o período a mais de 30 *e* aumenta seus créditos; ações que
  reduzem não são bloqueadas.
- **Formato do "falta cursar":** o SRS só exige `.xlsx`. O leitor procura
  códigos de disciplina (`AAA0000`) em qualquer célula; códigos optativos são
  marcados pendentes se o código ou uma das opções aparece. O menor período
  pendente vira o "Período atual". Arquivo inválido não altera nada.
- **Vagas** são derivadas das matrículas registradas (TBD-19), dentro de uma
  transação, e verificadas de novo no momento da confirmação.
- **Alertas da coordenação** (conflito de horário na mesma disciplina,
  impacto em matrículas ao editar) retornam HTTP 409 e exigem confirmação.
- **Sessão:** token aleatório em cookie HttpOnly; no banco só fica o hash.
- **Status de turma** existe como entidade (siglas AP, CP, CL…), mas o SRS
  não define o significado de cada sigla; nenhuma regra depende dele.
- **Banco relacional:** o SRS cita um modelo relacional de 20 tabelas; por
  requisito deste projeto foi usado banco JSON local. As coleções espelham as
  tabelas (cursos, grades, disciplinas, turmas, falta_cursar, planos…), e
  trocar o banco exige só novos repositórios.

## Fora do escopo

- Integração real com o SAU (simulada, conforme o SRS).
