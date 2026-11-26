"""Confirmacao de publicacao do modo two-step.

Duas formas, sempre com a palavra "publicar" digitada por quem confirma:
- no terminal, quando ha terminal interativo;
- numa pagina local (127.0.0.1) aberta no navegador, quando nao ha terminal.

Nunca existe opcao para pular a pergunta. Um pedido aprovado vai de pending/ para approved/.
Limite honesto: um agente com navegador proprio poderia clicar na pagina. Para agentes
assim, o modo direct e a escolha clara; o two-step protege contra o erro, nao contra um
agente decidido a publicar.
"""

import argparse
import hmac
import html
import json
import os
import secrets
import sys
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs

import seguranca

PALAVRA = "publicar"
HOST_LOCAL = "127.0.0.1"
TEMPO_PADRAO = 300
TENTATIVAS = 3
LIMITE_CORPO = 4096
DESCARTE_MAXIMO = 65536


class ErroDeConfirmacao(Exception):
    """A confirmacao nao pode ser feita desse jeito."""


def pasta_pedidos():
    return seguranca.pasta_de_dados() / "pending"


def pasta_aprovados():
    return seguranca.pasta_de_dados() / "approved"


def carregar_pedido(pedido_id: str) -> dict:
    pedido_id = seguranca.validar_id(pedido_id)
    try:
        pedido = json.loads((pasta_pedidos() / f"{pedido_id}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as erro:
        raise ErroDeConfirmacao("pedido nao encontrado") from erro
    if not isinstance(pedido, dict) or not isinstance(pedido.get("text"), str):
        raise ErroDeConfirmacao("pedido com formato invalido")
    pedido["id"] = pedido_id
    return pedido


def listar_pedidos() -> list:
    pasta = pasta_pedidos()
    if not pasta.exists():
        return []
    return sorted(arquivo.stem for arquivo in pasta.glob("*.json") if seguranca.ID_VALIDO.match(arquivo.stem))


def aprovar(pedido_id: str) -> None:
    """Move o pedido para approved/. A publicacao em si e feita a partir de la."""
    pedido_id = seguranca.validar_id(pedido_id)
    destino = pasta_aprovados()
    destino.mkdir(parents=True, exist_ok=True)
    os.replace(pasta_pedidos() / f"{pedido_id}.json", destino / f"{pedido_id}.json")


def tem_terminal() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


def confirmar_no_terminal(pedido: dict, entrada=input, saida=print, eh_terminal=tem_terminal) -> bool:
    if not eh_terminal():
        raise ErroDeConfirmacao("sem terminal interativo; use a pagina local")
    saida("Post a publicar:\n")
    saida(pedido["text"])
    resposta = entrada(f'\nDigite "{PALAVRA}" para confirmar (qualquer outra coisa cancela): ')
    return resposta.strip().lower() == PALAVRA


def _formulario(pedido: dict, aviso: str = "") -> bytes:
    texto = html.escape(pedido["text"])
    mensagem = f"<p><strong>{html.escape(aviso)}</strong></p>" if aviso else ""
    pagina = (
        "<!doctype html><meta charset='utf-8'><title>Confirmar publicacao</title>"
        "<style>body{font-family:sans-serif;max-width:640px;margin:2rem auto;padding:0 1rem}"
        "pre{white-space:pre-wrap;background:#f4f4f4;padding:1rem;border-radius:6px}</style>"
        f"<h1>Confirmar publicacao</h1>{mensagem}<pre>{texto}</pre>"
        f"<form method='post'><label>Digite <b>{PALAVRA}</b> para confirmar: "
        "<input name='palavra' autocomplete='off' autofocus></label> "
        "<button type='submit'>Confirmar</button> "
        "<button type='submit' name='acao' value='cancelar'>Cancelar</button></form>"
    )
    return pagina.encode()


def _criar_tratador(pedido: dict, token: str, resultado: dict, host_permitidos: set):
    caminho = f"/c/{token}"

    class Tratador(BaseHTTPRequestHandler):
        def _descartar_corpo(self) -> None:
            # Ler o corpo antes de recusar evita que o sistema derrube a conexao no meio da resposta
            try:
                tamanho = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                return
            if 0 < tamanho <= DESCARTE_MAXIMO:
                self.rfile.read(tamanho)

        def _liberado(self) -> bool:
            # Confere o Host (contra DNS rebinding) e o caminho secreto de uso unico
            if self.headers.get("Host", "") not in host_permitidos:
                self._descartar_corpo()
                self.send_error(403)
                return False
            if not hmac.compare_digest(self.path.encode(), caminho.encode()):
                self._descartar_corpo()
                self.send_error(404)
                return False
            return True

        def _responder(self, status: int, corpo: bytes):
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(corpo)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'",
            )
            self.end_headers()
            self.wfile.write(corpo)

        def do_GET(self):
            if self._liberado():
                self._responder(200, _formulario(pedido))

        def do_POST(self):
            if not self._liberado():
                return
            try:
                tamanho = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                tamanho = LIMITE_CORPO + 1
            if tamanho > LIMITE_CORPO:
                self._descartar_corpo()
                self.send_error(413)
                return
            campos = parse_qs(self.rfile.read(tamanho).decode("utf-8", errors="replace"))
            if (campos.get("acao") or [""])[0] == "cancelar":
                resultado["aprovado"] = False
                self._responder(200, b"<!doctype html><meta charset='utf-8'><p>Cancelado. Pode fechar esta aba.</p>")
                return
            if (campos.get("palavra") or [""])[0].strip().lower() == PALAVRA:
                resultado["aprovado"] = True
                self._responder(200, b"<!doctype html><meta charset='utf-8'><p>Confirmado. Pode fechar esta aba.</p>")
                return
            resultado["erros"] = resultado.get("erros", 0) + 1
            if resultado["erros"] >= TENTATIVAS:
                resultado["aprovado"] = False
                self._responder(200, b"<!doctype html><meta charset='utf-8'><p>Tentativas esgotadas.</p>")
                return
            self._responder(200, _formulario(pedido, f'Digite exatamente "{PALAVRA}".'))

        def log_message(self, formato, *args):
            pass

    return Tratador


def confirmar_na_pagina(pedido: dict, abrir_navegador=None, tempo: int = TEMPO_PADRAO) -> bool:
    # Resolvido na chamada (e nao na definicao) para poder ser trocado nos testes
    abrir_navegador = abrir_navegador or webbrowser.open
    resultado: dict = {}
    token = secrets.token_urlsafe(24)
    servidor = HTTPServer((HOST_LOCAL, 0), lambda *a, **k: None)
    porta = servidor.server_address[1]
    servidor.RequestHandlerClass = _criar_tratador(
        pedido, token, resultado, {f"{HOST_LOCAL}:{porta}", f"localhost:{porta}"}
    )
    servidor.timeout = 0.5
    try:
        abrir_navegador(f"http://{HOST_LOCAL}:{porta}/c/{token}")
        fim = time.monotonic() + tempo
        while "aprovado" not in resultado and time.monotonic() < fim:
            servidor.handle_request()
    finally:
        servidor.server_close()
    return resultado.get("aprovado", False)


def decidir(pedido: dict, forcar_pagina: bool = False, **opcoes) -> bool:
    """Usa o terminal quando existe e a pagina local quando nao existe."""
    if forcar_pagina or not tem_terminal():
        return confirmar_na_pagina(pedido, **opcoes)
    return confirmar_no_terminal(pedido)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="confirm.py", description="Confirma publicacoes do two-step")
    sub = parser.add_subparsers(dest="comando", required=True)
    sub.add_parser("list", help="lista os pedidos que esperam confirmacao")
    publicar = sub.add_parser("publish", help="confirma um pedido")
    publicar.add_argument("pedido_id")
    publicar.add_argument("--web", action="store_true", help="usa a pagina local mesmo havendo terminal")
    args = parser.parse_args(argv)
    try:
        if args.comando == "list":
            for pedido_id in listar_pedidos():
                print(pedido_id)
            return 0
        pedido = carregar_pedido(args.pedido_id)
        if decidir(pedido, forcar_pagina=args.web):
            aprovar(pedido["id"])
            print(f"Pedido aprovado: {pedido['id']}")
            return 0
        print("Pedido nao confirmado.")
        return 1
    except (ErroDeConfirmacao, ValueError) as erro:
        print(f"Erro: {erro}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
