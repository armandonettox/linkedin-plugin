"""Servidor MCP do LinkedIn. As ferramentas registradas dependem do modo (seguranca.py)."""

import asyncio
import functools
import os
import threading

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

import auth
import erros
import fila
import login_vnc
import navegador
import seguranca

mcp = FastMCP("linkedin")


def _login_do_backend():
    """Modulo que cuida do login: o navegador do plugin ou o OAuth da API."""
    return navegador if seguranca.backend_atual() == "browser" else auth


def tratar_erros(funcao):
    """Devolve erro de validacao como resposta da ferramenta, sem derrubar o servidor."""

    @functools.wraps(funcao)
    def interna(*args, **kwargs):
        try:
            return funcao(*args, **kwargs)
        except (ValueError, erros.ErroDoPlugin, auth.ErroDeLogin) as erro:
            return {"erro": str(erro)}

    return interna


def _status_do_login() -> dict:
    """Status do login, com o andamento do login por noVNC quando houve uma sessao dele."""
    return {**_login_do_backend().status(), **login_vnc.estado()}


def get_account() -> dict:
    """Mostra o modo em vigor, o backend (api ou browser), o login e as ferramentas disponiveis."""
    modo = seguranca.modo_atual()
    return {
        "modo": modo,
        "backend": seguranca.backend_atual(),
        "login": _status_do_login(),
        "ferramentas": list(seguranca.ferramentas_do_modo(modo)),
    }


@tratar_erros
def start_login(timeout_seconds: int = 300) -> dict:
    """Abre o navegador para a PESSOA entrar no LinkedIn e autorizar.

    Normalmente espera ate concluir. Com o login por noVNC ligado (servidor sem tela), responde na hora
    com o endereco e a senha temporaria do VNC: repasse os dois a pessoa e confirme depois com auth_status.
    """
    tempo = max(30, min(int(timeout_seconds), 600))
    if login_vnc.habilitado() and seguranca.backend_atual() == "browser":
        return login_vnc.iniciar(tempo)
    return _login_do_backend().login(tempo=tempo)


def auth_status() -> dict:
    """Diz se ha login e de quem. Nunca devolve o token nem a sessao do navegador."""
    return _status_do_login()


@tratar_erros
def create_draft(kind: str, text: str, link: str = "", media_path: str = "", poll_question: str = "",
                 poll_options: list[str] | None = None, poll_duration: str = "THREE_DAYS",
                 link_title: str = "") -> dict:
    """Cria um rascunho local. kind: text, image, link, document, poll ou video.

    image, document e video exigem media_path (arquivo dentro da pasta de midia); use upload_media
    para gerar esse caminho quando so se tem os bytes do arquivo, nao um caminho no servidor.
    link exige link https (link_title e opcional); poll exige poll_question e de 2 a 4 poll_options.
    Nesta versao a API publica text e link; os demais tipos ficam guardados como rascunho.
    """
    return fila.criar_rascunho(kind, text, link, media_path, poll_question, poll_options, poll_duration,
                               link_title=link_title)


@tratar_erros
def upload_media(kind: str, content_base64: str, extension: str = "") -> dict:
    """Grava um arquivo enviado em base64 na pasta de midia do servidor e devolve o media_path.

    Para quem fala com o servidor pela rede (MCP por HTTP) e nao tem como escrever direto na pasta
    de midia dele: manda os bytes do arquivo aqui, em base64, e usa o media_path devolvido em create_draft.
    kind: image, document ou video (mesmos tipos de create_draft). extension: com ponto (ex: .png,
    .jpg, .jpeg, .gif, .pdf, .mp4); pode ficar vazia quando o tipo so aceita uma extensao
    (document = .pdf, video = .mp4).
    """
    return fila.salvar_midia(kind, content_base64, extension)


def list_drafts() -> dict:
    """Lista os rascunhos locais e o status de cada um."""
    return {"rascunhos": fila.listar_rascunhos()}


@tratar_erros
def delete_draft(draft_id: str) -> dict:
    """Apaga um rascunho local, junto com o agendamento e os pedidos dele."""
    return fila.apagar_rascunho(draft_id)


@tratar_erros
def schedule_post(draft_id: str, publish_at: str) -> dict:
    """Poe um rascunho na fila local. publish_at em ISO 8601 com fuso (ex: 2026-12-01T09:00:00-03:00).

    So entra na agenda do proprio LinkedIn (visivel e cancelavel no site) quando, depois,
    schedule_on_linkedin for chamado para esse rascunho.
    """
    return fila.agendar(draft_id, publish_at)


@tratar_erros
def schedule_on_linkedin(draft_id: str) -> dict:
    """Entrega ao LinkedIn um rascunho ja na fila local (schedule_post), com a data e hora de la.

    So no backend de navegador e no modo direct. O post passa a aparecer na agenda do proprio
    LinkedIn (visivel e cancelavel no site) e sai da fila local, para o run-due nao publicar de novo.
    """
    return fila.agendar_no_linkedin(draft_id, confirmado=True)


def list_queue() -> dict:
    """Lista os posts agendados, por data."""
    return {"fila": fila.listar_fila()}


@tratar_erros
def cancel_scheduled(draft_id: str) -> dict:
    """Tira um post da fila. O rascunho continua guardado."""
    return fila.cancelar_agendamento(draft_id)


@tratar_erros
def request_publish(draft_id: str) -> dict:
    """Modo two-step: cria o pedido de publicacao. A pessoa confirma com confirm.py publish <pedido>."""
    resultado = fila.pedir_publicacao(draft_id)
    resultado["como_confirmar"] = f"python confirm.py publish {resultado['pedido']}"
    return resultado


def check_pending_publish() -> dict:
    """Modo two-step: mostra os pedidos que esperam a confirmacao da pessoa."""
    return {"pedidos": fila.listar_pedidos_pendentes()}


@tratar_erros
def publish_post(draft_id: str) -> dict:
    """Modo direct: publica o rascunho agora."""
    return fila.publicar_agora(draft_id)


FERRAMENTAS = {
    "get_account": get_account,
    "start_login": start_login,
    "auth_status": auth_status,
    "create_draft": create_draft,
    "upload_media": upload_media,
    "list_drafts": list_drafts,
    "delete_draft": delete_draft,
    "schedule_post": schedule_post,
    "list_queue": list_queue,
    "cancel_scheduled": cancel_scheduled,
    "request_publish": request_publish,
    "check_pending_publish": check_pending_publish,
    "publish_post": publish_post,
    "schedule_on_linkedin": schedule_on_linkedin,
}


# Ferramentas que so leem: nao precisam esperar as que alteram a fila, os rascunhos ou o navegador
SOMENTE_LEITURA = frozenset({"get_account", "auth_status", "list_drafts", "list_queue", "check_pending_publish"})

_trava_das_ferramentas = threading.Lock()


def em_thread(funcao, com_trava: bool = True):
    """Roda a ferramenta numa thread, fora do laco assincrono do servidor MCP.

    O FastMCP executa ferramenta sincrona dentro do proprio laco, e o Playwright sincrono (login, publicar e
    agendar pelo navegador) recusa rodar ali. A trava mantem as ferramentas que alteram algo uma de cada vez,
    como era quando rodavam no proprio laco; as de leitura passam direto.
    """

    @functools.wraps(funcao)
    async def interna(*args, **kwargs):
        def chamar():
            if not com_trava:
                return funcao(*args, **kwargs)
            with _trava_das_ferramentas:
                return funcao(*args, **kwargs)

        return await asyncio.to_thread(chamar)

    return interna


def registrar_ferramentas(modo: str) -> None:
    """Registra so as ferramentas permitidas no modo. Ferramenta de fora nem existe."""
    for nome in seguranca.ferramentas_do_modo(modo):
        mcp.tool(name=nome)(em_thread(FERRAMENTAS[nome], com_trava=nome not in SOMENTE_LEITURA))


registrar_ferramentas(seguranca.modo_atual())

ENDERECOS_LOCAIS = ("127.0.0.1", "localhost", "::1")


def configurar_transporte(ambiente=None) -> str:
    """Escolhe como o servidor fala MCP: stdio (padrao) ou streamable-http numa rede privada.

    No modo HTTP o servidor nao tem login proprio: quem alcanca a porta usa as ferramentas do modo.
    Por isso so escuta fora do 127.0.0.1 quando LINKEDIN_HTTP_ALLOWED_HOSTS diz quais nomes aceita.
    """
    ambiente = os.environ if ambiente is None else ambiente
    transporte = ambiente.get("LINKEDIN_TRANSPORT", "stdio").strip().lower()
    if transporte == "stdio":
        return "stdio"
    if transporte != "streamable-http":
        raise ValueError("LINKEDIN_TRANSPORT deve ser stdio ou streamable-http")
    endereco = ambiente.get("LINKEDIN_HTTP_HOST", "127.0.0.1").strip()
    porta = int(ambiente.get("LINKEDIN_HTTP_PORT", "8780"))
    aceitos = [h.strip() for h in ambiente.get("LINKEDIN_HTTP_ALLOWED_HOSTS", "").split(",") if h.strip()]
    if endereco not in ENDERECOS_LOCAIS and not aceitos:
        raise ValueError("para escutar fora do 127.0.0.1 defina LINKEDIN_HTTP_ALLOWED_HOSTS (nomes aceitos, com porta)")
    mcp.settings.host = endereco
    mcp.settings.port = porta
    if aceitos:
        mcp.settings.transport_security = TransportSecuritySettings(
            enable_dns_rebinding_protection=True, allowed_hosts=aceitos
        )
    return "streamable-http"


if __name__ == "__main__":
    mcp.run(transport=configurar_transporte())
