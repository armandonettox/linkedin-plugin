"""Cliente da API oficial do LinkedIn (httpx): publicacao de posts de texto e de link.

Usa POST /rest/posts, com os cabecalhos LinkedIn-Version e X-Restli-Protocol-Version: 2.0.0.
O endereco base vem de LINKEDIN_API_BASE_URL, para os testes usarem um LinkedIn de mentira.
Imagem, documento, video e enquete ainda nao sao publicados (TipoNaoSuportado).

Regras de seguranca deste modulo:
- o token so sai daqui no cabecalho Authorization; nunca em erro, relatorio ou log;
- nao ha repeticao automatica do POST: um erro depois do envio e "incerto" (PublicacaoIncerta),
  porque o post pode ter sido publicado, e repetir criaria um post duplicado.
"""

import logging
import os
import re
from urllib.parse import urlparse

import httpx

import auth
from erros import ErroDeApi, PublicacaoIncerta, PublicadorIndisponivel, TipoNaoSuportado

# O log do httpx imprime enderecos completos; silenciar evita vazar dados no stderr
logging.getLogger("httpx").setLevel(logging.WARNING)

VERSAO_PADRAO = "202606"
TEMPO_LIMITE = 30
TIPOS_SUPORTADOS = ("text", "link")

VERSAO_VALIDA = re.compile(r"\A\d{6}\Z")
AUTOR_VALIDO = re.compile(r"\Aurn:li:person:[A-Za-z0-9_-]+\Z")
# Hashtag, ou um caractere reservado do formato de texto do LinkedIn
PADRAO_TEXTO = re.compile(r"#(?P<tag>\w+)|(?P<reservado>[|{}@\[\]()<>#\\*_~])")

# Erros de rede em que o pedido pode ter chegado ao LinkedIn
ERROS_INCERTOS = (httpx.ReadTimeout, httpx.WriteTimeout, httpx.ReadError, httpx.WriteError, httpx.RemoteProtocolError)


def versao_da_api() -> str:
    valor = os.environ.get("LINKEDIN_API_VERSION", "").strip()
    return valor if VERSAO_VALIDA.match(valor) else VERSAO_PADRAO


def formatar_comentario(texto: str) -> str:
    """Prepara o texto para o campo commentary.

    O LinkedIn le caracteres como ( ) [ ] _ * # @ como formatacao e corta o post se eles vierem
    soltos. Aqui eles ganham uma barra, e #palavra vira hashtag de verdade.
    """

    def trocar(achado):
        if achado.group("tag") is not None:
            tag = achado.group("tag").replace("_", "\\_")
            return "{hashtag|\\#|" + tag + "}"
        return "\\" + achado.group("reservado")

    return PADRAO_TEXTO.sub(trocar, texto)


def montar_corpo(rascunho: dict, autor: str) -> dict:
    corpo = {
        "author": autor,
        "commentary": formatar_comentario(rascunho["text"]),
        "visibility": "PUBLIC",
        "distribution": {
            "feedDistribution": "MAIN_FEED",
            "targetEntities": [],
            "thirdPartyDistributionChannels": [],
        },
        "lifecycleState": "PUBLISHED",
        "isReshareDisabledByAuthor": False,
    }
    if rascunho["kind"] == "link":
        link = rascunho["link"]
        titulo = rascunho.get("link_title") or urlparse(link).hostname or link
        corpo["content"] = {"article": {"source": link, "title": titulo}}
    return corpo


def _mensagem_do_erro(resposta: httpx.Response, token: str) -> str:
    try:
        mensagem = str(resposta.json().get("message", ""))
    except (ValueError, AttributeError):
        mensagem = ""
    return mensagem.replace(token, "[oculto]")[:200]


def enviar_post(corpo: dict, token: str) -> str:
    """Envia o post e devolve o identificador (urn). Um unico POST, sem repeticao."""
    try:
        resposta = httpx.post(
            f"{auth.base_api()}/rest/posts",
            json=corpo,
            headers={
                "Authorization": f"Bearer {token}",
                "LinkedIn-Version": versao_da_api(),
                "X-Restli-Protocol-Version": "2.0.0",
            },
            timeout=TEMPO_LIMITE,
        )
    except ERROS_INCERTOS as erro:
        raise PublicacaoIncerta(
            "o LinkedIn nao respondeu depois do envio; o post pode ter sido publicado. "
            "Confira no LinkedIn antes de tentar de novo."
        ) from erro
    except httpx.HTTPError as erro:
        raise ErroDeApi("nao foi possivel falar com o LinkedIn") from erro

    status = resposta.status_code
    if status == 201:
        return resposta.headers.get("x-restli-id", "")
    if status == 401:
        raise ErroDeApi("o LinkedIn recusou o login (token vencido ou revogado); chame start_login")
    if status == 403:
        raise ErroDeApi("sem permissao para publicar; confira o produto Share on LinkedIn e o escopo w_member_social")
    if status == 429:
        raise ErroDeApi("limite de publicacoes do LinkedIn atingido; tente mais tarde")
    if status >= 500:
        raise ErroDeApi(f"erro temporario no LinkedIn (status {status})")
    detalhe = _mensagem_do_erro(resposta, token)
    raise ErroDeApi(f"o LinkedIn recusou o post (status {status})" + (f": {detalhe}" if detalhe else ""))


def publicar(rascunho: dict) -> dict:
    """Publica um rascunho de texto ou de link. Devolve o urn e o endereco do post."""
    tipo = rascunho.get("kind")
    if tipo not in TIPOS_SUPORTADOS:
        raise TipoNaoSuportado(f"o tipo {tipo} ainda nao e publicado pela API nesta versao")
    try:
        dados = auth.obter_token_valido()
    except auth.ErroDeLogin as erro:
        raise PublicadorIndisponivel(str(erro)) from erro
    autor = str(dados.get("person_urn", ""))
    if not AUTOR_VALIDO.match(autor):
        raise PublicadorIndisponivel("o login nao tem o identificador da conta; faca o login de novo")
    urn = enviar_post(montar_corpo(rascunho, autor), dados["access_token"])
    return {"urn": urn, "url": f"https://www.linkedin.com/feed/update/{urn}/" if urn else ""}
