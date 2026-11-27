"""Sugere horarios de publicacao, no fuso da pessoa, prontos para o schedule_post.

Este script NAO descobre o melhor horario: ele so monta datas validas a partir dos dias e das
janelas que a pessoa escolheu (veja references/horarios.md). Cada data sai em formato ISO com fuso,
no maximo uma por dia, sempre no futuro, e com minutos que variam de um dia para o outro.

Exemplo:
    python sugerir_horarios.py --quantidade 4 --dias ter,qui --janelas 08:30-09:30,17:30-18:30
"""

import argparse
import json
import re
import sys
from datetime import date, datetime, time, timedelta, timezone

DIAS = ("seg", "ter", "qua", "qui", "sex", "sab", "dom")
NOMES = ("segunda", "terca", "quarta", "quinta", "sexta", "sabado", "domingo")
ANTECEDENCIA_MINUTOS = 15
PASSO_MINUTOS = 5
LIMITE_DE_DIAS = 400
FUSO_PADRAO = "-03:00"

JANELA = re.compile(r"\A(\d{2}):(\d{2})-(\d{2}):(\d{2})\Z")
DESLOCAMENTO = re.compile(r"\A([+-])(\d{2}):(\d{2})\Z")


def ler_fuso(texto: str):
    """Aceita um deslocamento como -03:00 ou, se o sistema tiver a base de fusos, America/Sao_Paulo."""
    achado = DESLOCAMENTO.match(texto)
    if achado:
        sinal = -1 if achado.group(1) == "-" else 1
        horas, minutos = int(achado.group(2)), int(achado.group(3))
        if horas > 14 or minutos > 59:
            raise ValueError(f"fuso invalido: {texto}")
        return timezone(sinal * timedelta(hours=horas, minutes=minutos))
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo(texto)
    except Exception as erro:
        raise ValueError(
            f"fuso desconhecido: {texto}. Use um deslocamento como -03:00 (Brasil, horario de Brasilia)."
        ) from erro


def ler_dias(texto: str) -> list:
    dias = []
    for parte in texto.split(","):
        nome = parte.strip().lower()
        if nome not in DIAS:
            raise ValueError(f"dia invalido: {parte!r}. Use {', '.join(DIAS)}")
        if DIAS.index(nome) not in dias:
            dias.append(DIAS.index(nome))
    if not dias:
        raise ValueError("informe ao menos um dia")
    return dias


def ler_janelas(texto: str) -> list:
    """Cada janela e HH:MM-HH:MM. Devolve pares (inicio, fim) em minutos desde a meia-noite."""
    janelas = []
    for parte in texto.split(","):
        achado = JANELA.match(parte.strip())
        if not achado:
            raise ValueError(f"janela invalida: {parte!r}. Use HH:MM-HH:MM, por exemplo 08:30-09:30")
        h1, m1, h2, m2 = (int(g) for g in achado.groups())
        if h1 > 23 or h2 > 23 or m1 > 59 or m2 > 59:
            raise ValueError(f"horario invalido na janela {parte!r}")
        inicio, fim = h1 * 60 + m1, h2 * 60 + m2
        if fim <= inicio:
            raise ValueError(f"a janela {parte!r} precisa terminar depois de comecar")
        janelas.append((inicio, fim))
    return janelas


def horario_na_janela(janela: tuple, indice: int) -> time:
    """Escolhe um minuto dentro da janela, de forma repetivel e variando a cada post."""
    inicio, fim = janela
    sobra = fim - inicio
    deslocamento = ((indice * 23) % max(sobra, 1)) // PASSO_MINUTOS * PASSO_MINUTOS
    minuto = inicio + deslocamento
    return time(minuto // 60, minuto % 60)


def sugerir(quantidade: int, dias: list, janelas: list, fuso, inicio: date = None, agora: datetime = None) -> list:
    if not 1 <= quantidade <= 60:
        raise ValueError("a quantidade precisa ficar entre 1 e 60")
    agora = (agora or datetime.now(timezone.utc)).astimezone(fuso)
    limite = agora + timedelta(minutes=ANTECEDENCIA_MINUTOS)
    dia = max(inicio or agora.date(), agora.date())
    sugestoes = []
    for _ in range(LIMITE_DE_DIAS):
        if dia.weekday() in dias:
            janela = janelas[len(sugestoes) % len(janelas)]
            quando = datetime.combine(dia, horario_na_janela(janela, len(sugestoes)), tzinfo=fuso)
            if quando > limite:
                sugestoes.append({"data": quando.isoformat(), "dia": NOMES[dia.weekday()]})
                if len(sugestoes) == quantidade:
                    return sugestoes
        dia += timedelta(days=1)
    raise ValueError("nao foi possivel montar essa quantidade de horarios; revise os dias e a quantidade")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="sugerir_horarios.py", description="Sugere horarios para o schedule_post")
    parser.add_argument("--quantidade", type=int, default=3, help="quantos horarios (1 a 60)")
    parser.add_argument("--dias", default="ter,qua,qui", help="dias da semana: seg,ter,qua,qui,sex,sab,dom")
    parser.add_argument("--janelas", default="08:30-09:30", help="janelas HH:MM-HH:MM separadas por virgula")
    parser.add_argument("--fuso", default=FUSO_PADRAO, help="deslocamento como -03:00 ou nome do fuso")
    parser.add_argument("--inicio", help="primeira data possivel, AAAA-MM-DD (padrao: hoje)")
    args = parser.parse_args(argv)
    try:
        inicio = date.fromisoformat(args.inicio) if args.inicio else None
        sugestoes = sugerir(args.quantidade, ler_dias(args.dias), ler_janelas(args.janelas), ler_fuso(args.fuso), inicio)
    except ValueError as erro:
        print(f"Erro: {erro}", file=sys.stderr)
        return 2
    print(json.dumps(sugestoes, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
