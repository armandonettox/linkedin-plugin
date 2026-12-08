"""Rascunhos, fila de agendamento e o comando run-due, guardados em ~/.linkedin-plugin.

O LinkedIn nao agenda por API, entao o agendamento e feito aqui: cada rascunho agendado vira
um arquivo em queue/, e o comando `python fila.py run-due` cuida do que ja venceu, conforme o modo:
- draft: nao publica nada; os vencidos ficam parados e sao listados como bloqueados.
- two-step: cria um pedido de confirmacao para cada vencido (quem publica e confirm.py) e
  publica os pedidos que a pessoa ja aprovou.
- direct: publica os vencidos.

Pastas: drafts/, queue/, pending/ (pedidos), approved/ (aprovados), published/, failed/.
"""

import argparse
import base64
import binascii
import contextlib
import json
import os
import re
import secrets
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import seguranca
from erros import ErroDePagina, PublicacaoIncerta, PublicadorIndisponivel, TipoNaoSuportado

MAX_TENTATIVAS = 3
TEMPO_TRAVA = 600
DURACOES_DE_ENQUETE = ("ONE_DAY", "THREE_DAYS", "SEVEN_DAYS", "FOURTEEN_DAYS")
EXTENSOES = {
    "image": {".png", ".jpg", ".jpeg", ".gif"},
    "document": {".pdf"},
    "video": {".mp4"},
}
# Limite de bytes por tipo, para nao encher o disco com um envio so
TAMANHO_MAXIMO = {
    "image": 20 * 1024 * 1024,
    "document": 20 * 1024 * 1024,
    "video": 200 * 1024 * 1024,
}
# Campos extras que cada tipo exige. O resto precisa ficar vazio.
EXIGE = {
    "text": set(),
    "image": {"media_path"},
    "link": {"link"},
    "document": {"media_path"},
    "poll": {"poll"},
    "video": {"media_path"},
}
LINK_VALIDO = re.compile(r"\Ahttps://[^\s/?#]+(?:[/?#]\S*)?\Z")


def publicador_padrao(rascunho: dict) -> dict:
    # Import tardio: listar e agendar nao dependem da API, do navegador nem do login
    if seguranca.backend_atual() == "browser":
        import navegador

        return navegador.publicar(rascunho)
    import linkedin_api

    return linkedin_api.publicar(rascunho)


# Apoio ao armazenamento

def _pasta(nome: str) -> Path:
    return seguranca.pasta_de_dados() / nome


def _arquivo(nome: str, item_id: str) -> Path:
    return _pasta(nome) / f"{seguranca.validar_id(item_id)}.json"


def _gravar(caminho: Path, dados: dict) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    temporario = caminho.with_suffix(".tmp")
    temporario.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
    os.replace(temporario, caminho)


def _ler(caminho: Path):
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return dados if isinstance(dados, dict) else None


def _remover(caminho: Path) -> bool:
    try:
        caminho.unlink()
        return True
    except OSError:
        return False


def _arquivos(nome: str) -> list:
    pasta = _pasta(nome)
    if not pasta.exists():
        return []
    return sorted(a for a in pasta.glob("*.json") if seguranca.ID_VALIDO.match(a.stem))


def _agora() -> datetime:
    return datetime.now(timezone.utc)


def _previa(texto: str) -> str:
    return " ".join(texto.split())[:80]


def _novo_id() -> str:
    return secrets.token_hex(8)


# Validacao

def validar_link(link: str) -> str:
    if not isinstance(link, str) or len(link) > 2000 or not LINK_VALIDO.match(link):
        raise ValueError("o link precisa comecar com https:// e nao ter espacos")
    return link


def validar_midia(tipo: str, caminho: str) -> str:
    """Aceita so arquivo existente dentro da pasta de midia, com a extensao do tipo."""
    if not isinstance(caminho, str) or not caminho.strip():
        raise ValueError("falta o arquivo de midia")
    base = seguranca.pasta_de_midia().resolve()
    candidato = Path(caminho)
    if not candidato.is_absolute():
        candidato = base / candidato
    resolvido = candidato.resolve()
    if not resolvido.is_relative_to(base):
        raise ValueError("o arquivo de midia precisa estar dentro da pasta de midia")
    if resolvido.suffix.lower() not in EXTENSOES[tipo]:
        permitidas = ", ".join(sorted(EXTENSOES[tipo]))
        raise ValueError(f"extensao nao aceita para {tipo} (use {permitidas})")
    if not resolvido.is_file():
        raise ValueError("o arquivo de midia nao existe")
    return str(resolvido)


def salvar_midia(tipo: str, conteudo_base64: str, extensao: str = "") -> dict:
    """Decodifica um arquivo em base64 e grava na pasta de midia, pronto para usar em media_path.

    Existe porque quem chama o servidor pela rede (MCP por HTTP) nao tem como escrever direto
    na pasta de midia do servidor; so pode mandar o conteudo. O nome do arquivo e sempre gerado
    aqui (nunca vem de fora), para a pasta de midia nunca receber um caminho ou nome arbitrario.
    """
    if tipo not in EXTENSOES:
        raise ValueError(f"tipo de midia invalido (use {', '.join(sorted(EXTENSOES))})")
    permitidas = EXTENSOES[tipo]
    ext = (extensao or "").strip().lower()
    if ext and not ext.startswith("."):
        ext = f".{ext}"
    if not ext and len(permitidas) == 1:
        ext = next(iter(permitidas))
    if ext not in permitidas:
        raise ValueError(f"extensao nao aceita para {tipo} (use {', '.join(sorted(permitidas))})")
    if not isinstance(conteudo_base64, str) or not conteudo_base64.strip():
        raise ValueError("falta o conteudo do arquivo em base64")
    try:
        bruto = base64.b64decode(conteudo_base64, validate=True)
    except (ValueError, binascii.Error) as erro:
        raise ValueError("conteudo base64 invalido") from erro
    if not bruto:
        raise ValueError("o arquivo decodificado ficou vazio")
    limite = TAMANHO_MAXIMO[tipo]
    if len(bruto) > limite:
        raise ValueError(f"arquivo maior que o limite de {limite // (1024 * 1024)} MB para {tipo}")
    pasta = seguranca.pasta_de_midia()
    pasta.mkdir(parents=True, exist_ok=True)
    caminho = (pasta / f"{_novo_id()}{ext}").resolve()
    caminho.write_bytes(bruto)
    media_path = validar_midia(tipo, str(caminho))
    return {"media_path": media_path, "bytes": len(bruto)}


def validar_enquete(pergunta: str, opcoes, duracao: str) -> dict:
    if not isinstance(pergunta, str) or not 1 <= len(pergunta.strip()) <= 140:
        raise ValueError("a pergunta da enquete precisa ter de 1 a 140 caracteres")
    if not isinstance(opcoes, (list, tuple)) or not 2 <= len(opcoes) <= 4:
        raise ValueError("a enquete precisa ter de 2 a 4 opcoes")
    limpas = []
    for opcao in opcoes:
        if not isinstance(opcao, str) or not 1 <= len(opcao.strip()) <= 30:
            raise ValueError("cada opcao da enquete precisa ter de 1 a 30 caracteres")
        limpas.append(opcao.strip())
    if duracao not in DURACOES_DE_ENQUETE:
        raise ValueError("duracao da enquete invalida")
    return {"question": pergunta.strip(), "options": limpas, "duration": duracao}


def _data_com_fuso(valor: str) -> datetime:
    try:
        data = datetime.fromisoformat(valor)
    except (TypeError, ValueError) as erro:
        raise ValueError("data invalida; use ISO 8601, por exemplo 2026-12-01T09:00:00-03:00") from erro
    if data.tzinfo is None:
        raise ValueError("a data precisa ter fuso horario, por exemplo -03:00 ou Z")
    return data.astimezone(timezone.utc)


# Rascunhos

def criar_rascunho(tipo, texto, link="", media_path="", poll_question="", poll_options=None,
                   poll_duration="THREE_DAYS", agora=None, link_title="") -> dict:
    if tipo not in seguranca.TIPOS_DE_POST:
        raise ValueError(f"tipo desconhecido: {tipo}")
    texto = seguranca.validar_texto(texto)
    enquete = bool(poll_question or poll_options)
    dados = {"link": bool(link), "media_path": bool(media_path), "poll": enquete}
    for campo, preenchido in dados.items():
        if preenchido and campo not in EXIGE[tipo]:
            raise ValueError(f"o campo {campo} nao se aplica ao tipo {tipo}")
        if not preenchido and campo in EXIGE[tipo]:
            raise ValueError(f"o tipo {tipo} precisa do campo {campo}")
    if link_title:
        if tipo != "link":
            raise ValueError("o titulo do link so se aplica ao tipo link")
        if not isinstance(link_title, str) or len(link_title) > 200 or "\n" in link_title or "\r" in link_title:
            raise ValueError("o titulo do link precisa ter ate 200 caracteres, em uma linha")
    rascunho = {
        "id": _novo_id(),
        "kind": tipo,
        "text": texto,
        "link": validar_link(link) if link else "",
        "link_title": link_title.strip() if link_title else "",
        "media_path": validar_midia(tipo, media_path) if media_path else "",
        "poll": validar_enquete(poll_question, poll_options, poll_duration) if enquete else None,
        "created_at": (agora or _agora()).astimezone(timezone.utc).isoformat(),
    }
    _gravar(_arquivo("drafts", rascunho["id"]), rascunho)
    return {"id": rascunho["id"], "kind": tipo, "previa": _previa(texto)}


def carregar_rascunho(draft_id: str) -> dict:
    rascunho = _ler(_arquivo("drafts", draft_id))
    if not rascunho:
        raise ValueError("rascunho nao encontrado")
    return rascunho


def _status(draft_id: str) -> str:
    if _arquivo("queue", draft_id).exists():
        return "agendado"
    if any((_ler(a) or {}).get("draft_id") == draft_id for a in _arquivos("pending")):
        return "aguardando-confirmacao"
    return "rascunho"


def listar_rascunhos() -> list:
    itens = []
    for arquivo in _arquivos("drafts"):
        r = _ler(arquivo)
        if r:
            itens.append({"id": r["id"], "kind": r["kind"], "previa": _previa(r["text"]), "status": _status(r["id"])})
    return itens


def apagar_rascunho(draft_id: str) -> dict:
    """Apaga o rascunho e tudo que depende dele (agendamento e pedidos pendentes)."""
    apagado = _remover(_arquivo("drafts", draft_id))
    _remover(_arquivo("queue", draft_id))
    for arquivo in _arquivos("pending"):
        if (_ler(arquivo) or {}).get("draft_id") == draft_id:
            _remover(arquivo)
    return {"apagado": apagado}


# Fila

def agendar(draft_id: str, publish_at: str, agora=None) -> dict:
    carregar_rascunho(draft_id)
    quando = _data_com_fuso(publish_at)
    if quando <= (agora or _agora()):
        raise ValueError("a data precisa estar no futuro")
    _gravar(_arquivo("queue", draft_id), {"draft_id": draft_id, "publish_at": quando.isoformat(), "attempts": 0})
    return {"draft_id": draft_id, "publish_at": quando.isoformat()}


def listar_fila() -> list:
    itens = []
    for arquivo in _arquivos("queue"):
        item = _ler(arquivo)
        rascunho = _ler(_arquivo("drafts", arquivo.stem)) if item else None
        if item and rascunho:
            itens.append(
                {"draft_id": item["draft_id"], "publish_at": item["publish_at"], "kind": rascunho["kind"],
                 "previa": _previa(rascunho["text"]), "tentativas": item.get("attempts", 0)}
            )
    return sorted(itens, key=lambda i: i["publish_at"])


def cancelar_agendamento(draft_id: str) -> dict:
    return {"cancelado": _remover(_arquivo("queue", draft_id))}


# Pedidos do two-step

def pedir_publicacao(draft_id: str) -> dict:
    """Cria o pedido que a pessoa confirma com confirm.py. Repetir o pedido devolve o mesmo."""
    rascunho = carregar_rascunho(draft_id)
    for arquivo in _arquivos("pending"):
        existente = _ler(arquivo) or {}
        if existente.get("draft_id") == draft_id:
            return {"pedido": arquivo.stem, "ja_existia": True}
    pedido_id = _novo_id()
    _gravar(_arquivo("pending", pedido_id), {"id": pedido_id, "draft_id": draft_id, "kind": rascunho["kind"], "text": rascunho["text"]})
    return {"pedido": pedido_id, "ja_existia": False}


def listar_pedidos_pendentes() -> list:
    pedidos = []
    for arquivo in _arquivos("pending"):
        p = _ler(arquivo)
        if p:
            pedidos.append({"pedido": arquivo.stem, "draft_id": p.get("draft_id"), "kind": p.get("kind"), "previa": _previa(p.get("text", ""))})
    return pedidos


# Publicacao

def _publicar(rascunho: dict, publicador) -> dict:
    # Confere o texto de novo, na hora de sair: o arquivo do rascunho pode ter sido mexido depois de criado
    seguranca.validar_texto(rascunho["text"])
    if rascunho["media_path"]:
        # Confere de novo: o arquivo pode ter mudado ou sumido desde o rascunho
        validar_midia(rascunho["kind"], rascunho["media_path"])
    resultado = publicador(rascunho)
    publicado = dict(rascunho, result=resultado, published_at=_agora().isoformat())
    _gravar(_arquivo("published", rascunho["id"]), publicado)
    _remover(_arquivo("drafts", rascunho["id"]))
    _remover(_arquivo("queue", rascunho["id"]))
    for arquivo in _arquivos("pending") + _arquivos("approved"):
        if (_ler(arquivo) or {}).get("draft_id") == rascunho["id"]:
            _remover(arquivo)
    return resultado


def agendador_padrao(rascunho: dict, quando) -> dict:
    # So o backend de navegador agenda pelo LinkedIn: a API oficial nao tem agendamento
    if seguranca.backend_atual() != "browser":
        raise PublicadorIndisponivel("agendar pelo LinkedIn so existe no backend de navegador (LINKEDIN_BACKEND=browser)")
    import navegador

    return navegador.agendar(rascunho, quando)


def agendar_no_linkedin(draft_id: str, agendador=None, confirmado: bool = False, agora=None) -> dict:
    """Entrega ao proprio LinkedIn um post da fila local, com a data e a hora da fila.

    O LinkedIn passa a guardar o agendamento (visivel e cancelavel no site) e o item sai da fila local,
    para o run-due nao publicar o mesmo post de novo. Isso compromete o post para uma data futura, entao
    so vale no modo direct ou com a confirmacao explicita de quem esta no terminal (`confirmado`).
    """
    if seguranca.modo_atual() != "direct" and not confirmado:
        raise ValueError("agendar pelo LinkedIn exige o modo direct ou a confirmacao da pessoa (--sim)")
    rascunho = carregar_rascunho(draft_id)
    item = _ler(_arquivo("queue", draft_id))
    if not item:
        raise ValueError("o rascunho nao esta na fila local; agende primeiro com schedule_post")
    quando = datetime.fromisoformat(item["publish_at"])
    if rascunho["media_path"]:
        validar_midia(rascunho["kind"], rascunho["media_path"])
    try:
        resultado = (agendador or agendador_padrao)(rascunho, quando)
    except PublicacaoIncerta as erro:
        # Pode ter sido agendado: sai da fila local sem repetir, e a pessoa confere a lista do LinkedIn
        _falha_definitiva(rascunho, str(erro))
        raise
    agendado = dict(rascunho, linkedin_schedule=resultado, scheduled_on_linkedin_at=_agora().isoformat())
    _gravar(_arquivo("scheduled_linkedin", draft_id), agendado)
    _remover(_arquivo("drafts", draft_id))
    _remover(_arquivo("queue", draft_id))
    for arquivo in _arquivos("pending") + _arquivos("approved"):
        if (_ler(arquivo) or {}).get("draft_id") == draft_id:
            _remover(arquivo)
    return {"draft_id": draft_id, "publish_at": quando.isoformat(), "agendado_no_linkedin": True}


def publicar_agora(draft_id: str, publicador=None) -> dict:
    """Publica um rascunho agora. So no modo direct."""
    if seguranca.modo_atual() != "direct":
        raise ValueError("publicar direto so e permitido no modo direct")
    return _publicar(carregar_rascunho(draft_id), publicador or publicador_padrao)


@contextlib.contextmanager
def _trava():
    caminho = _pasta("queue") / ".run-due.lock"
    caminho.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(2):
        try:
            descritor = os.open(caminho, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            try:
                velha = time.time() - caminho.stat().st_mtime > TEMPO_TRAVA
            except OSError:
                velha = True
            if not velha:
                raise ValueError("o run-due ja esta rodando") from None
            _remover(caminho)
    else:
        raise ValueError("nao foi possivel travar o run-due")
    os.close(descritor)
    try:
        yield
    finally:
        _remover(caminho)


def _vencidos(agora: datetime) -> list:
    vencidos = []
    for arquivo in _arquivos("queue"):
        item = _ler(arquivo)
        if item is None:
            continue
        try:
            if datetime.fromisoformat(item["publish_at"]) <= agora:
                vencidos.append(item)
        except (KeyError, ValueError):
            continue
    return sorted(vencidos, key=lambda i: i["publish_at"])


def _registrar_falha(item: dict, erro: Exception) -> bool:
    """Soma a tentativa. Depois de MAX_TENTATIVAS o item vai para failed/. Devolve True se foi."""
    item["attempts"] = item.get("attempts", 0) + 1
    item["last_error"] = str(erro)[:200]
    if item["attempts"] >= MAX_TENTATIVAS:
        _gravar(_arquivo("failed", item["draft_id"]), item)
        _remover(_arquivo("queue", item["draft_id"]))
        return True
    _gravar(_arquivo("queue", item["draft_id"]), item)
    return False


def _falha_definitiva(rascunho: dict, motivo: str) -> None:
    """Tira o post de qualquer fila e guarda em failed/, sem nova tentativa automatica."""
    _gravar(_arquivo("failed", rascunho["id"]), {"draft_id": rascunho["id"], "last_error": motivo[:200]})
    _remover(_arquivo("queue", rascunho["id"]))
    for arquivo in _arquivos("pending") + _arquivos("approved"):
        if (_ler(arquivo) or {}).get("draft_id") == rascunho["id"]:
            _remover(arquivo)


def _publicar_com_registro(rascunho, item, publicador, rel) -> bool:
    """Publica um rascunho e anota o resultado. Devolve False se o publicador esta indisponivel."""
    try:
        _publicar(rascunho, publicador)
    except PublicadorIndisponivel as erro:
        rel["indisponivel"] = True
        rel["motivo"] = str(erro)[:200]
        return False
    except TipoNaoSuportado as erro:
        # Fica onde esta, sem gastar tentativa, e os outros posts seguem
        rel["erros"].append({"draft_id": rascunho["id"], "erro": str(erro)[:200]})
        return True
    except PublicacaoIncerta as erro:
        # O post pode ter sido publicado: repetir criaria um duplicado
        _falha_definitiva(rascunho, str(erro))
        rel["erros"].append({"draft_id": rascunho["id"], "erro": str(erro)[:200], "incerto": True})
        return True
    except Exception as erro:  # a falha de um post nao pode parar os outros
        if item is not None:
            _registrar_falha(item, erro)
        rel["erros"].append({"draft_id": rascunho["id"], "erro": str(erro)[:200]})
        return True
    rel["publicados"].append(rascunho["id"])
    return True


def run_due(publicador=None, agora=None, modo=None) -> dict:
    """Cuida do que venceu na fila, conforme o modo. Devolve um relatorio."""
    modo = modo or seguranca.modo_atual()
    publicador = publicador or publicador_padrao
    agora = agora or _agora()
    rel = {"modo": modo, "publicados": [], "pedidos_criados": [], "bloqueados": [], "erros": [], "indisponivel": False, "motivo": ""}

    if modo == "draft":
        rel["bloqueados"] = [i["draft_id"] for i in _vencidos(agora)]
        return rel

    with _trava():
        if modo == "two-step":
            for arquivo in _arquivos("approved"):
                aprovado = _ler(arquivo) or {}
                rascunho = _ler(_arquivo("drafts", aprovado.get("draft_id", ""))) if seguranca.ID_VALIDO.match(aprovado.get("draft_id", "")) else None
                if rascunho and not _publicar_com_registro(rascunho, None, publicador, rel):
                    return rel

        for item in _vencidos(agora):
            rascunho = _ler(_arquivo("drafts", item["draft_id"]))
            if not rascunho:
                _remover(_arquivo("queue", item["draft_id"]))
                rel["erros"].append({"draft_id": item["draft_id"], "erro": "rascunho nao encontrado"})
                continue
            if modo == "two-step":
                pedir_publicacao(item["draft_id"])
                _remover(_arquivo("queue", item["draft_id"]))
                rel["pedidos_criados"].append(item["draft_id"])
            elif not _publicar_com_registro(rascunho, item, publicador, rel):
                break
    return rel


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="fila.py", description="Fila de posts agendados")
    sub = parser.add_subparsers(dest="comando", required=True)
    sub.add_parser("run-due", help="cuida do que ja venceu, conforme o modo")
    sub.add_parser("list", help="lista a fila")
    agenda = sub.add_parser("agendar-linkedin", help="entrega um post da fila ao agendador do proprio LinkedIn")
    agenda.add_argument("draft_id", help="id do rascunho, que ja precisa estar na fila")
    agenda.add_argument("--sim", action="store_true", help="confirma que a pessoa quer agendar de verdade")
    args = parser.parse_args(argv)
    try:
        if args.comando == "run-due":
            resultado = run_due()
        elif args.comando == "agendar-linkedin":
            resultado = agendar_no_linkedin(args.draft_id, confirmado=args.sim)
        else:
            resultado = listar_fila()
    except (ValueError, PublicadorIndisponivel, PublicacaoIncerta, ErroDePagina) as erro:
        print(f"Erro: {erro}", file=sys.stderr)
        return 1
    print(json.dumps(resultado, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
