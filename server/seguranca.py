"""Modos de publicacao e regras de seguranca do servidor.

Tres modos, do mais cauteloso ao mais livre:
- draft: so cria e guarda rascunhos locais. Nada vai para o LinkedIn.
- two-step: o agente prepara o pedido; quem publica e o comando confirm.py, no terminal
  ou numa pagina local.
- direct: o agente publica sozinho. Precisa ser escolhido de forma explicita.
"""

import os
import re
from pathlib import Path

MODO_PADRAO = "draft"
MODOS = ("draft", "two-step", "direct")

# Tipos de post que o plugin sabe montar
TIPOS_DE_POST = ("text", "image", "link", "document", "poll", "video")

# Limite de caracteres do texto de um post no LinkedIn
LIMITE_TEXTO = 3000

# Ferramentas que existem em qualquer modo
FERRAMENTAS_BASE = (
    "get_account",
    "start_login",
    "auth_status",
    "create_draft",
    "upload_media",
    "list_drafts",
    "delete_draft",
    "schedule_post",
    "list_queue",
    "cancel_scheduled",
)

FERRAMENTAS_POR_MODO = {
    "draft": FERRAMENTAS_BASE,
    "two-step": FERRAMENTAS_BASE + ("request_publish", "check_pending_publish"),
    # schedule_on_linkedin so aqui: a ferramenta chama agendar_no_linkedin com confirmado=True,
    # que so e seguro quando o modo ja e direct (ver a checagem em fila.agendar_no_linkedin)
    "direct": FERRAMENTAS_BASE + ("publish_post", "schedule_on_linkedin"),
}


# Identificador de rascunho ou pedido: so hexadecimal, sem caminho nem quebra de linha
ID_VALIDO = re.compile(r"\A[a-f0-9]{16,32}\Z")


def validar_id(valor: str) -> str:
    """Aceita so identificadores gerados pelo plugin. Levanta ValueError nos demais."""
    if not isinstance(valor, str) or not ID_VALIDO.match(valor):
        raise ValueError("identificador invalido")
    return valor


def pasta_de_dados() -> Path:
    """Pasta dos dados do usuario, fora da pasta do plugin."""
    return Path(os.environ.get("LINKEDIN_DATA_DIR") or Path.home() / ".linkedin-plugin")


def pasta_de_midia() -> Path:
    """Unica pasta de onde o plugin aceita imagens, PDFs e videos para postar."""
    return Path(os.environ.get("LINKEDIN_MEDIA_DIR") or pasta_de_dados() / "media")


def modo_atual() -> str:
    """Le LINKEDIN_MODE. Valor ausente ou desconhecido cai no modo mais seguro."""
    valor = os.environ.get("LINKEDIN_MODE", MODO_PADRAO).strip().lower()
    return valor if valor in MODOS else MODO_PADRAO


def ferramentas_do_modo(modo: str) -> tuple:
    return FERRAMENTAS_POR_MODO.get(modo, FERRAMENTAS_POR_MODO[MODO_PADRAO])


def navegador_liberado() -> bool:
    """O modo de navegador so liga com LINKEDIN_ALLOW_BROWSER=1, nunca por padrao."""
    return os.environ.get("LINKEDIN_ALLOW_BROWSER", "").strip() == "1"


def backend_atual() -> str:
    """api (padrao) ou browser. Sem a liberacao explicita, browser cai em api."""
    valor = os.environ.get("LINKEDIN_BACKEND", "api").strip().lower()
    if valor == "browser" and navegador_liberado():
        return "browser"
    return "api"


# Padroes de credencial conhecidos. Valem para qualquer agente, porque a conferencia e do servidor;
# o hook do Claude Code (hooks/pre_publish_guard.py) usa os mesmos padroes, e um teste confere que sao iguais.
PADROES_SEGREDO = (
    re.compile(r"AQ[A-Za-z0-9_\-]{60,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9._\-]{20,}"),
    re.compile(r"(?i)client_secret\s*[:=]\s*\S{8,}"),
)


def validar_texto(texto: str) -> str:
    """Confere o texto do post. Devolve o texto limpo ou levanta ValueError."""
    if not isinstance(texto, str) or not texto.strip():
        raise ValueError("o texto do post nao pode ficar vazio")
    if len(texto) > LIMITE_TEXTO:
        raise ValueError(f"o texto passa de {LIMITE_TEXTO} caracteres")
    for padrao in PADROES_SEGREDO:
        if padrao.search(texto):
            # A mensagem nunca repete o trecho achado
            raise ValueError("o texto parece conter uma credencial (token, Bearer ou client_secret); tire antes de postar")
    return texto.strip()
