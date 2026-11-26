"""Login no LinkedIn pelo navegador (OAuth 2.0), com status e logout.

Como funciona: o servidor abre a pagina de login do LinkedIn no navegador, a PESSOA entra e
autoriza, e o LinkedIn devolve um codigo para um servidor local que escuta so em 127.0.0.1.
O codigo vira um token, guardado em token.json na pasta de dados. A senha nunca passa por aqui.

O login pode ser iniciado por um agente (ferramenta start_login) ou pelo terminal
(python auth.py login). Nos dois casos a autorizacao e feita pela pessoa, no navegador.
O app e criado pela propria pessoa no LinkedIn Developers (escopo w_member_social).
"""

import argparse
import hmac
import html
import json
import logging
import os
import secrets
import sys
import threading
import time
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

import seguranca

# O log do httpx imprime enderecos completos; silenciar evita vazar codigos no stderr
logging.getLogger("httpx").setLevel(logging.WARNING)

ESCOPOS = "openid profile w_member_social"
PORTA_PADRAO = 8765
TEMPO_PADRAO = 300
HOST_LOCAL = "127.0.0.1"


class ErroDeLogin(Exception):
    """Falha no login, com mensagem segura para mostrar (nunca contem token nem codigo)."""


def base_auth() -> str:
    return os.environ.get("LINKEDIN_AUTH_BASE_URL", "https://www.linkedin.com").rstrip("/")


def base_api() -> str:
    return os.environ.get("LINKEDIN_API_BASE_URL", "https://api.linkedin.com").rstrip("/")


def porta_local() -> int:
    try:
        porta = int(os.environ.get("LINKEDIN_REDIRECT_PORT", PORTA_PADRAO))
    except ValueError:
        return PORTA_PADRAO
    return porta if 1024 <= porta <= 65535 else PORTA_PADRAO


def endereco_de_retorno() -> str:
    return f"http://{HOST_LOCAL}:{porta_local()}/callback"


def caminho_token():
    return seguranca.pasta_de_dados() / "token.json"


def carregar_cliente() -> tuple:
    """Le o client id e o client secret do app da pessoa (ambiente ou client.json)."""
    client_id = os.environ.get("LINKEDIN_CLIENT_ID", "").strip()
    client_secret = os.environ.get("LINKEDIN_CLIENT_SECRET", "").strip()
    if not (client_id and client_secret):
        arquivo = seguranca.pasta_de_dados() / "client.json"
        try:
            dados = json.loads(arquivo.read_text(encoding="utf-8"))
            client_id = str(dados.get("client_id", "")).strip()
            client_secret = str(dados.get("client_secret", "")).strip()
        except (OSError, ValueError):
            pass
    if not (client_id and client_secret):
        raise ErroDeLogin(
            "faltam o client id e o client secret do app do LinkedIn "
            "(LINKEDIN_CLIENT_ID e LINKEDIN_CLIENT_SECRET, ou client.json na pasta de dados)"
        )
    return client_id, client_secret


def montar_endereco_de_login(client_id: str, state: str) -> str:
    consulta = urlencode(
        {
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": endereco_de_retorno(),
            "state": state,
            "scope": ESCOPOS,
        }
    )
    return f"{base_auth()}/oauth/v2/authorization?{consulta}"


def _pagina(texto: str) -> bytes:
    corpo = html.escape(texto)
    return f"<!doctype html><meta charset='utf-8'><title>linkedin-plugin</title><p>{corpo}</p>".encode()


def _criar_tratador(state_esperado: str, resultado: dict):
    class Tratador(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlparse(self.path)
            if url.path != "/callback":
                self.send_error(404)
                return
            params = parse_qs(url.query)
            state = (params.get("state") or [""])[0]
            if not hmac.compare_digest(state.encode(), state_esperado.encode()):
                self._responder(400, "Pedido invalido. Volte ao agente e tente de novo.")
                resultado["erro"] = "a resposta do LinkedIn nao bate com o pedido de login (state)"
                return
            if "error" in params:
                self._responder(200, "Login cancelado. Pode fechar esta aba.")
                resultado["erro"] = "o login foi cancelado ou negado no LinkedIn"
                return
            codigo = (params.get("code") or [""])[0]
            if not codigo:
                self._responder(400, "Resposta sem codigo.")
                resultado["erro"] = "o LinkedIn nao devolveu o codigo de login"
                return
            self._responder(200, "Login feito. Pode fechar esta aba.")
            resultado["codigo"] = codigo

        def _responder(self, status: int, texto: str):
            corpo = _pagina(texto)
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(corpo)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(corpo)

        def log_message(self, formato, *args):
            pass

    return Tratador


def _esperar_codigo(state: str, abrir, endereco: str, tempo: int) -> str:
    resultado: dict = {}
    try:
        servidor = HTTPServer((HOST_LOCAL, porta_local()), _criar_tratador(state, resultado))
    except OSError as erro:
        raise ErroDeLogin(f"a porta {porta_local()} esta ocupada; defina LINKEDIN_REDIRECT_PORT") from erro
    servidor.timeout = 0.5
    try:
        abrir(endereco)
        fim = time.monotonic() + tempo
        while not resultado and time.monotonic() < fim:
            servidor.handle_request()
    finally:
        servidor.server_close()
    if "codigo" in resultado:
        return resultado["codigo"]
    raise ErroDeLogin(resultado.get("erro", "o login nao foi concluido a tempo"))


def _trocar_codigo(codigo: str, client_id: str, client_secret: str) -> dict:
    resposta = httpx.post(
        f"{base_auth()}/oauth/v2/accessToken",
        data={
            "grant_type": "authorization_code",
            "code": codigo,
            "redirect_uri": endereco_de_retorno(),
            "client_id": client_id,
            "client_secret": client_secret,
        },
        timeout=20,
    )
    if resposta.status_code != 200:
        raise ErroDeLogin(f"o LinkedIn recusou o codigo de login (status {resposta.status_code})")
    dados = resposta.json()
    if not dados.get("access_token"):
        raise ErroDeLogin("o LinkedIn nao devolveu um token")
    return dados


def _buscar_perfil(token: str) -> dict:
    resposta = httpx.get(
        f"{base_api()}/v2/userinfo",
        headers={"Authorization": f"Bearer {token}"},
        timeout=20,
    )
    if resposta.status_code != 200:
        raise ErroDeLogin(f"nao foi possivel confirmar a conta (status {resposta.status_code})")
    perfil = resposta.json()
    if not perfil.get("sub"):
        raise ErroDeLogin("o LinkedIn nao informou o identificador da conta")
    return perfil


def _salvar_token(dados: dict) -> None:
    caminho = caminho_token()
    caminho.parent.mkdir(parents=True, exist_ok=True)
    temporario = caminho.with_suffix(".tmp")
    temporario.write_text(json.dumps(dados), encoding="utf-8")
    try:
        os.chmod(temporario, 0o600)
    except OSError:
        pass
    os.replace(temporario, caminho)


def _ler_token() -> dict:
    try:
        dados = json.loads(caminho_token().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return dados if isinstance(dados, dict) else {}


def obter_token_valido() -> dict:
    """Devolve os dados do login se houver e nao estiverem vencidos. Uso interno do servidor."""
    dados = _ler_token()
    if not dados.get("access_token"):
        raise ErroDeLogin("nao ha login; chame start_login")
    try:
        vencido = int(dados.get("expires_at", 0)) <= time.time()
    except (TypeError, ValueError):
        vencido = True
    if vencido:
        raise ErroDeLogin("o login expirou; chame start_login")
    return dados


def login(abrir_navegador=webbrowser.open, tempo: int = TEMPO_PADRAO) -> dict:
    """Faz o login pelo navegador. Devolve a conta e a validade, nunca o token."""
    client_id, client_secret = carregar_cliente()
    state = secrets.token_urlsafe(24)
    endereco = montar_endereco_de_login(client_id, state)
    codigo = _esperar_codigo(state, abrir_navegador, endereco, tempo)
    token = _trocar_codigo(codigo, client_id, client_secret)
    perfil = _buscar_perfil(token["access_token"])
    expira_em = int(time.time()) + int(token.get("expires_in", 0))
    _salvar_token(
        {
            "access_token": token["access_token"],
            "expires_at": expira_em,
            "scope": token.get("scope", ESCOPOS),
            "person_urn": f"urn:li:person:{perfil['sub']}",
            "name": perfil.get("name", ""),
        }
    )
    return {"conta": perfil.get("name", ""), "expira_em": _iso(expira_em)}


def _iso(instante: int) -> str:
    return datetime.fromtimestamp(instante, tz=timezone.utc).isoformat()


def status() -> dict:
    """Mostra se ha login e de quem, sem nunca devolver o token."""
    dados = _ler_token()
    if not dados.get("access_token"):
        return {"logado": False}
    expira = int(dados.get("expires_at", 0))
    return {
        "logado": True,
        "conta": dados.get("name", ""),
        "expira_em": _iso(expira),
        "expirado": expira <= time.time(),
    }


def logout() -> dict:
    """Revoga o token no LinkedIn (se possivel) e apaga o arquivo local."""
    dados = _ler_token()
    if dados.get("access_token"):
        try:
            client_id, client_secret = carregar_cliente()
            httpx.post(
                f"{base_auth()}/oauth/v2/revoke",
                data={"client_id": client_id, "client_secret": client_secret, "token": dados["access_token"]},
                timeout=20,
            )
        except (ErroDeLogin, httpx.HTTPError):
            pass
    try:
        caminho_token().unlink()
        return {"removido": True}
    except OSError:
        return {"removido": False}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="auth.py", description="Login do linkedin-plugin")
    parser.add_argument("comando", choices=("login", "status", "logout"))
    parser.add_argument("--tempo", type=int, default=TEMPO_PADRAO, help="segundos de espera pelo login")
    args = parser.parse_args(argv)
    try:
        if args.comando == "login":
            print("Abrindo o navegador. Entre no LinkedIn e autorize o acesso.")
            resultado = login(tempo=args.tempo)
        elif args.comando == "status":
            resultado = status()
        else:
            resultado = logout()
    except ErroDeLogin as erro:
        print(f"Erro: {erro}", file=sys.stderr)
        return 1
    print(json.dumps(resultado, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
