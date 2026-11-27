"""Aponta vicios de texto generico (o tipo que parece escrito por IA) em um post de LinkedIn.

O script so analisa: nao reescreve nada. Quem reescreve e quem escreve o post, no jeito da pessoa
(veja references/linguagem-humana.md). Nenhuma regra aqui prova que um texto foi escrito por IA; elas
apontam trechos que costumam soar vagos, cheios de enchimento ou repetitivos.

Uso:
    python revisar_texto.py arquivo.txt          le um arquivo
    python revisar_texto.py -                    le da entrada padrao
    python revisar_texto.py arquivo.txt --falhar sai com codigo 1 se achar algo
"""

import argparse
import json
import re
import statistics
import sys
import unicodedata

LIMITE_DE_TEXTO = 3000
MAXIMO_DE_HASHTAGS = 5
MAXIMO_DE_EXCLAMACOES = 2
MAXIMO_DE_TRAVESSOES = 1
MINIMO_DE_FRASES_PARA_RITMO = 6
VARIACAO_MINIMA_DO_RITMO = 0.25

# Faixas de emoji conferidas por numero, para este arquivo nao conter nenhum
FAIXAS_DE_EMOJI = ((0x1F300, 0x1FAFF), (0x2600, 0x27BF), (0x1F000, 0x1F2FF))

# Expressoes de enchimento, sem acento (o texto e comparado sem acento e sem maiuscula)
ENCHIMENTO = {
    "no mundo atual": "diga o fato concreto em vez de abrir com o cenario geral",
    "nos dias de hoje": "diga o fato concreto em vez de abrir com o cenario geral",
    "no cenario atual": "diga o fato concreto em vez de abrir com o cenario geral",
    "em constante evolucao": "troque por o que mudou de verdade",
    "e importante ressaltar": "corte e va direto ao ponto",
    "vale ressaltar": "corte e va direto ao ponto",
    "vale destacar": "corte e va direto ao ponto",
    "e fundamental": "diga por que, com um exemplo",
    "mergulhar": "use ver, estudar ou testar",
    "mergulhe": "use veja, estude ou teste",
    "jornada": "use o nome do que aconteceu (projeto, mudanca, estudo)",
    "desbloquear": "diga o que passa a ser possivel",
    "desbloqueie": "diga o que passa a ser possivel",
    "potencializar": "diga o que melhora e em quanto, se souber",
    "potencialize": "diga o que melhora e em quanto, se souber",
    "alavancar": "use usar ou aproveitar",
    "alavanque": "use use ou aproveite",
    "revolucionar": "evite: diga o que mudou na pratica",
    "revolucionario": "evite: diga o que mudou na pratica",
    "game changer": "evite: diga o que mudou na pratica",
    "sinergia": "diga quem faz o que",
    "holistico": "diga o que esta incluido",
    "robusto": "diga o que ele aguenta ou garante",
    "leve para o proximo nivel": "diga o que passa a ser possivel",
    "levar para o proximo nivel": "diga o que passa a ser possivel",
    "sem mais delongas": "corte",
    "vamos la": "corte e comece",
    "aqui esta": "entregue o texto sem apresentar",
    "segue o post": "entregue o texto sem apresentar",
    "espero que isso ajude": "corte",
    "em resumo": "feche com uma ideia sua, nao com um resumo do que acabou de dizer",
    "em conclusao": "feche com uma ideia sua, nao com um resumo do que acabou de dizer",
    "ao final do dia": "corte ou diga o que quer dizer",
    "voce ja parou para pensar": "comece com o fato ou a historia, nao com uma pergunta generica",
    "ninguem te conta": "evite isca; diga o que voce aprendeu",
    "imperdivel": "evite: mostre o motivo",
}

# Estrutura "nao e X, e Y" (e variantes), muito repetida em texto gerado
NAO_E_X_E_Y = re.compile(r"\bnao (?:e|foi|sao|se trata)\b[^.\n!?]{1,70}?[,;:—-] ?(?:e|sao|mas)\b")
HASHTAG = re.compile(r"(?<!\w)#\w+")
MARCADOR_MARKDOWN = re.compile(r"\*\*[^*\n]+\*\*|__[^_\n]+__|^#{1,6} ", re.MULTILINE)
TRAVESSOES = ("—", "–")


def sem_acento(texto: str) -> str:
    """Tira acento e maiuscula sem mudar o tamanho do texto, para as posicoes baterem."""
    return "".join(unicodedata.normalize("NFD", c)[0].lower() for c in texto)


def numero_da_linha(texto: str, posicao: int) -> int:
    return texto.count("\n", 0, posicao) + 1


def trecho(texto: str, inicio: int, fim: int) -> str:
    return " ".join(texto[inicio:fim].split())[:70]


def achar(tipo: str, texto: str, inicio: int, fim: int, sugestao: str) -> dict:
    return {"tipo": tipo, "linha": numero_da_linha(texto, inicio), "trecho": trecho(texto, inicio, fim), "sugestao": sugestao}


def e_emoji(caractere: str) -> bool:
    ponto = ord(caractere)
    return any(a <= ponto <= b for a, b in FAIXAS_DE_EMOJI)


def frases(texto: str) -> list:
    partes = re.split(r"(?<=[.!?])\s+|\n+", texto)
    return [p for p in (parte.strip() for parte in partes) if len(p.split()) >= 2]


def revisar(texto: str) -> dict:
    achados = []
    base = sem_acento(texto)

    for expressao, sugestao in ENCHIMENTO.items():
        for achado in re.finditer(r"\b" + re.escape(expressao) + r"\b", base):
            achados.append(achar("enchimento", texto, achado.start(), achado.end(), f"{sugestao}"))

    for achado in NAO_E_X_E_Y.finditer(base):
        achados.append(achar("nao-e-x-e-y", texto, achado.start(), achado.end(),
                             "diga direto o que a coisa e, sem negar primeiro uma ideia que ninguem tinha"))

    posicoes_de_travessao = [i for i, c in enumerate(texto) if c in TRAVESSOES]
    if len(posicoes_de_travessao) > MAXIMO_DE_TRAVESSOES:
        for posicao in posicoes_de_travessao[MAXIMO_DE_TRAVESSOES:]:
            achados.append(achar("travessao", texto, max(posicao - 20, 0), posicao + 20,
                                 "troque por ponto ou virgula; travessao em excesso e marca de texto gerado"))

    for posicao, caractere in enumerate(texto):
        if e_emoji(caractere):
            achados.append(achar("emoji", texto, posicao, posicao + 1, "tire o emoji, a menos que a pessoa tenha pedido"))

    hashtags = list(HASHTAG.finditer(texto))
    if len(hashtags) > MAXIMO_DE_HASHTAGS:
        achado = hashtags[MAXIMO_DE_HASHTAGS]
        achados.append(achar("hashtags-demais", texto, achado.start(), achado.end(),
                             f"use de 3 a {MAXIMO_DE_HASHTAGS} hashtags, as mais ligadas ao assunto"))

    if texto.count("!") > MAXIMO_DE_EXCLAMACOES:
        posicao = texto.index("!", texto.index("!") + 1)
        achados.append(achar("exclamacao", texto, max(posicao - 25, 0), posicao + 1,
                             "exclamacao em excesso soa como anuncio; deixe so uma, se for o caso"))

    for achado in MARCADOR_MARKDOWN.finditer(texto):
        achados.append(achar("markdown", texto, achado.start(), achado.end(),
                             "o LinkedIn nao mostra negrito nem titulo do markdown; tire os asteriscos e os #"))

    primeira = next((linha for linha in texto.splitlines() if linha.strip()), "")
    if primeira.strip().endswith("?") and len(primeira.split()) < 12:
        inicio = texto.index(primeira)
        achados.append(achar("abertura-com-pergunta", texto, inicio, inicio + len(primeira),
                             "pergunta generica no comeco e comum em texto gerado; so mantenha se for muito especifica"))

    lista = frases(texto)
    if len(lista) >= MINIMO_DE_FRASES_PARA_RITMO:
        tamanhos = [len(f.split()) for f in lista]
        media = statistics.mean(tamanhos)
        if media and statistics.pstdev(tamanhos) / media < VARIACAO_MINIMA_DO_RITMO:
            achados.append({"tipo": "ritmo-uniforme", "linha": 1, "trecho": "",
                            "sugestao": "as frases tem quase o mesmo tamanho; misture frases curtas com uma mais longa"})

    achados.sort(key=lambda a: (a["linha"], a["tipo"]))
    return {
        "caracteres": len(texto),
        "acima_do_limite": len(texto) > LIMITE_DE_TEXTO,
        "total": len(achados),
        "achados": achados,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="revisar_texto.py", description="Aponta vicios de texto generico")
    parser.add_argument("arquivo", help="arquivo de texto, ou - para ler da entrada padrao")
    parser.add_argument("--falhar", action="store_true", help="sai com codigo 1 se achar algo")
    args = parser.parse_args(argv)
    try:
        texto = sys.stdin.read() if args.arquivo == "-" else open(args.arquivo, encoding="utf-8").read()
    except OSError as erro:
        print(f"Erro: nao foi possivel ler o texto ({erro.strerror})", file=sys.stderr)
        return 2
    resultado = revisar(texto)
    print(json.dumps(resultado, ensure_ascii=False, indent=2))
    return 1 if args.falhar and resultado["total"] else 0


if __name__ == "__main__":
    sys.exit(main())
