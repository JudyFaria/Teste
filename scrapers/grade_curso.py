import argparse
import json
import re
from pathlib import Path

import requests
from bs4 import BeautifulSoup

padrao_codigo = re.compile(r'^[A-Z]{3}\d{4}$')
padrao_periodo = re.compile(r'(\d+)[ºo°]?\s*PER[IÍ]ODO', re.IGNORECASE)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
}


def buscar_html_do_curso(slug_curso):
    """
    Busca a página de periodização direto do site -- não precisa baixar
    nada manualmente. O 'slug' é a parte do link depois de /ccg/, sem o
    .html (ex: 'eng_computacao', 'design', 'ciencia_computacao').
    """
    url = f"https://www.puc-rio.br/ensinopesq/ccg/{slug_curso}.html"
    resposta = requests.get(url, headers=HEADERS, timeout=15)
    resposta.raise_for_status()
    return resposta.content  # bytes brutos -- deixa o BeautifulSoup detectar a codificação


def _tabela_curriculo_atual(tabelas):
    """
    Acha a tabela do currículo mais recente pelo rótulo (o que NÃO diz
    "anterior a XXXX"), em vez de assumir uma posição fixa -- necessário
    porque a ordem das tabelas varia de curso pra curso (em Engenharia de
    Computação, por exemplo, o currículo antigo "0" vem antes do "1").
    """
    for tabela in tabelas:
        rotulo_el = tabela.find_previous(['h1', 'h2', 'h3', 'h4', 'strong', 'b'])
        rotulo = rotulo_el.get_text(strip=True) if rotulo_el else ''
        if 'anterior' not in rotulo.lower():
            return tabela, rotulo
    return tabelas[0], None


def extrair_periodo_curriculo_atual(html_content):
    """
    codigo -> periodo, usando só o currículo mais recente da página.
    Quando o mesmo código aparece em mais de um período, fica o menor.
    """
    soup = BeautifulSoup(html_content, 'html.parser')
    tabelas = soup.find_all('table', class_='ccg_tabela_periodizacao')
    tabela_atual, rotulo = _tabela_curriculo_atual(tabelas)

    periodo_atual = None
    mapeamento = {}

    for linha in tabela_atual.find_all('tr'):
        colunas = linha.find_all('td')
        if not colunas:
            continue

        if len(colunas) == 1:
            texto = colunas[0].get_text().replace('\xa0', '').strip()
            match_periodo = padrao_periodo.search(texto)
            if match_periodo:
                periodo_atual = int(match_periodo.group(1))
            continue

        codigo = colunas[0].get_text().replace('\xa0', '').strip()
        if padrao_codigo.match(codigo) and periodo_atual is not None:
            if codigo not in mapeamento or periodo_atual < mapeamento[codigo]:
                mapeamento[codigo] = periodo_atual

    return dict(sorted(mapeamento.items())), rotulo


padrao_rotulo = re.compile(r'Periodiza\S*\s*-\s*(.+?)\s*\(Curr\S*\s+(\d{4})\)',
                           re.IGNORECASE)


def extrair_grade_completa(html_content):
    """
    Grade do currículo atual linha a linha, como a página mostra: cada
    período com seus códigos, nome e créditos -- inclusive códigos que se
    repetem (ex: ELO0900 em três períodos com créditos diferentes). Linhas
    de "PERÍODO LETIVO INDETERMINADO" vão para 'sem_periodo'.
    """
    soup = BeautifulSoup(html_content, 'html.parser')
    tabelas = soup.find_all('table', class_='ccg_tabela_periodizacao')
    tabela_atual, rotulo = _tabela_curriculo_atual(tabelas)

    match_rotulo = padrao_rotulo.search(rotulo or '')
    grade = {
        "curso": match_rotulo.group(1).strip() if match_rotulo else None,
        "ano": int(match_rotulo.group(2)) if match_rotulo else None,
        "rotulo": rotulo,
        "periodos": [],
        "sem_periodo": [],
    }
    destino = None
    for linha in tabela_atual.find_all('tr'):
        colunas = [c.get_text(' ', strip=True).replace('\xa0', ' ')
                   for c in linha.find_all('td')]
        if not colunas:
            continue
        if len(colunas) == 1:
            match_periodo = padrao_periodo.search(colunas[0])
            if match_periodo:
                destino = {"numero": int(match_periodo.group(1)),
                           "codigos": []}
                grade["periodos"].append(destino)
            elif 'INDETERMINADO' in colunas[0].upper():
                destino = {"codigos": grade["sem_periodo"]}
            continue
        codigo = colunas[0].strip()
        if not padrao_codigo.match(codigo) or destino is None:
            continue
        nome = ' '.join(colunas[1].split()) if len(colunas) > 1 else ''
        creditos = colunas[2].strip() if len(colunas) > 2 else ''
        destino["codigos"].append({
            "codigo": codigo,
            "nome": nome,
            "creditos": int(creditos) if creditos.isdigit() else None,
        })
    return grade


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Captura código->período do currículo atual de um curso da PUC-Rio."
    )
    parser.add_argument(
        "curso",
        help="Slug do curso, igual aparece no link (ex: eng_computacao, design, ciencia_computacao)",
    )
    args = parser.parse_args()
    slug = args.curso

    print(f"Buscando periodização de '{slug}'...")
    html = buscar_html_do_curso(slug)
    periodos, rotulo_curriculo = extrair_periodo_curriculo_atual(html)

    caminho_periodos = f"data/periodos_curriculo_atual_{slug}.json"
    with open(caminho_periodos, "w", encoding="utf-8") as file:
        json.dump(periodos, file, ensure_ascii=False, indent=4)

    # Grade completa (créditos de cada vaga, códigos repetidos), usada pelo
    # importador do GradeFlow (gradeflow.infrastructure.import_puc).
    caminho_grade = f"data/grade_{slug}.json"
    with open(caminho_grade, "w", encoding="utf-8") as file:
        json.dump(extrair_grade_completa(html), file, ensure_ascii=False,
                  indent=4)

    # Acrescenta os códigos descobertos na lista central de matérias, sem
    # apagar o que já estava lá (de execuções anteriores/outros cursos).
    caminho_lista = Path("data/lista_materias.json")
    codigos_existentes = set()
    if caminho_lista.exists():
        with open(caminho_lista, "r", encoding="utf-8") as file:
            codigos_existentes = set(json.load(file))

    codigos_novos = set(periodos.keys()) - codigos_existentes
    codigos_finais = sorted(codigos_existentes | codigos_novos)

    with open(caminho_lista, "w", encoding="utf-8") as file:
        json.dump(codigos_finais, file, ensure_ascii=False, indent=4)

    print(f"Currículo usado pro período: '{rotulo_curriculo}'")
    print(f"{len(periodos)} matérias com período salvas em '{caminho_periodos}'.")
    print(f"Grade completa salva em '{caminho_grade}'.")
    print(
        f"{len(codigos_novos)} código(s) novo(s) acrescentado(s) em 'lista_materias.json' "
        f"({len(codigos_finais)} no total)."
    )