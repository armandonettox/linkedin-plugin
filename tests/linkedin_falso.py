"""LinkedIn de mentira para os testes: login OAuth, troca de codigo, perfil e revogacao.

Registra cada requisicao em `requisicoes`, para os testes provarem o que aconteceu e o que NAO aconteceu.
"""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

TOKEN_FALSO = "token-falso-0123456789"
CODIGO_FALSO = "codigo-falso-abc"
CLIENT_ID = "id-de-teste"
CLIENT_SECRET = "segredo-de-teste"
URN_DO_POST = "urn:li:share:7000000000000000001"


class LinkedInFalso:
    def __init__(self):
        self.requisicoes = []
        self.negar_login = False
        # Controle das respostas de /rest/posts: status fixo, mensagem e atraso para simular timeout
        self.resposta_posts = None
        self.mensagem_posts = ""
        self.atraso_posts = 0
        self._servidor = ThreadingHTTPServer(("127.0.0.1", 0), self._criar_tratador())
        self._thread = threading.Thread(target=self._servidor.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self._servidor.server_address[1]}"

    def iniciar(self):
        self._thread.start()
        return self

    def parar(self):
        self._servidor.shutdown()
        self._servidor.server_close()

    def chamadas(self, caminho: str) -> list:
        return [r for r in self.requisicoes if r["caminho"] == caminho]

    def _criar_tratador(self):
        falso = self

        class Tratador(BaseHTTPRequestHandler):
            def _registrar(self, corpo=None):
                url = urlparse(self.path)
                falso.requisicoes.append(
                    {"metodo": self.command, "caminho": url.path, "corpo": corpo, "cabecalhos": dict(self.headers)}
                )
                return url

            def _json(self, status, dados):
                corpo = json.dumps(dados).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)

            def do_GET(self):
                url = self._registrar()
                params = parse_qs(url.query)
                if url.path == "/oauth/v2/authorization":
                    retorno = params["redirect_uri"][0]
                    if falso.negar_login:
                        destino = f"{retorno}?error=access_denied&state={params['state'][0]}"
                    else:
                        destino = f"{retorno}?code={CODIGO_FALSO}&state={params['state'][0]}"
                    self.send_response(302)
                    self.send_header("Location", destino)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                elif url.path == "/v2/userinfo":
                    if self.headers.get("Authorization") == f"Bearer {TOKEN_FALSO}":
                        self._json(200, {"sub": "pessoa123", "name": "Pessoa de Teste"})
                    else:
                        self._json(401, {"erro": "sem autorizacao"})
                else:
                    self._json(404, {})

            def _post_de_conteudo(self, bruto):
                url = self._registrar(json.loads(bruto or b"{}"))
                if falso.atraso_posts:
                    time.sleep(falso.atraso_posts)
                if self.headers.get("Authorization") != f"Bearer {TOKEN_FALSO}":
                    self._json(401, {"message": "token invalido"})
                elif falso.resposta_posts:
                    self._json(falso.resposta_posts, {"message": falso.mensagem_posts})
                else:
                    self.send_response(201)
                    self.send_header("x-restli-id", URN_DO_POST)
                    self.send_header("Content-Length", "0")
                    self.end_headers()

            def do_POST(self):
                tamanho = int(self.headers.get("Content-Length", "0"))
                bruto = self.rfile.read(tamanho)
                if urlparse(self.path).path == "/rest/posts":
                    self._post_de_conteudo(bruto)
                    return
                corpo = parse_qs(bruto.decode())
                url = self._registrar({k: v[0] for k, v in corpo.items()})
                if url.path == "/oauth/v2/accessToken":
                    certo = (
                        corpo.get("code") == [CODIGO_FALSO]
                        and corpo.get("client_secret") == [CLIENT_SECRET]
                        and corpo.get("client_id") == [CLIENT_ID]
                    )
                    if certo:
                        self._json(200, {"access_token": TOKEN_FALSO, "expires_in": 5184000, "scope": "w_member_social"})
                    else:
                        self._json(400, {"erro": "codigo ou credencial invalidos"})
                elif url.path == "/oauth/v2/revoke":
                    self._json(200, {})
                else:
                    self._json(404, {})

            def log_message(self, formato, *args):
                pass

        return Tratador
