"""Site do LinkedIn de mentira para os testes do navegador.

Tem o botao 'Comecar publicacao', uma caixa de texto, o botao de quem pode ver o post e o botao
'Publicar'. Registra o que foi digitado e cada clique em Publicar, para provar o que o plugin fez e
o que NAO fez. Cada defeito pode ser ligado de proposito para testar as travas.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAGINA = """<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8"><title>Feed</title></head>
<body>
<h1>Feed</h1>
__BOTAO__
<div id="aviso"></div>
<div id="caixa" role="dialog" aria-label="Criar um post" style="display:none">
  <button id="visibilidade" type="button">__VISIBILIDADE__</button>
  <div id="editor" role="textbox" contenteditable="true" aria-label="Editor de texto"></div>
  __PUBLICAR__
</div>
<script>
const caixa = document.getElementById('caixa');
const editor = document.getElementById('editor');
const abrir = document.getElementById('abrir');
const ignora = __IGNORA__;
const descarta = __DESCARTA__;
const altera = __ALTERA__;
const naoFecha = __NAO_FECHA__;
let cliques = 0;
if (abrir) abrir.onclick = () => {
  cliques += 1;
  if (ignora && cliques === 1) { return; }
  caixa.style.display = 'block';
};
editor.addEventListener('input', () => {
  fetch('/digitado', {method: 'POST', body: editor.innerText});
  if (descarta) { editor.innerText = ''; }
  if (altera) { editor.innerText = editor.innerText + ' x'; }
});
const publicar = document.getElementById('publicar');
if (publicar) publicar.onclick = () => {
  fetch('/publicar', {method: 'POST', body: editor.innerText});
  if (naoFecha) { return; }
  caixa.style.display = 'none';
  document.getElementById('aviso').innerHTML =
    '<a href="/feed/update/urn:li:activity:7000000000000000001/">Ver publica\\u00e7\\u00e3o</a>';
};
</script>
</body></html>"""

BOTAO_PT = '<button id="abrir" type="button">Começar publicação</button>'
BOTAO_PUBLICAR = '<button id="publicar" type="button">Publicar</button>'


def _js(valor: bool) -> str:
    return "true" if valor else "false"


class LinkedInWebFalso:
    def __init__(self):
        self.sessao_vencida = False
        self.sem_botao = False
        self.descarta_texto = False
        self.ignora_primeiro_clique = False
        self.altera_texto = False
        self.caixa_nao_fecha = False
        self.sem_botao_publicar = False
        self.dois_botoes_publicar = False
        self.botao_publicar_desabilitado = False
        self.visibilidade = "Post to Anyone"
        self.digitados = []
        self.publicados = []
        self._servidor = None

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self._servidor.server_address[1]}"

    def pagina(self) -> str:
        pagina = PAGINA.replace("__BOTAO__", "" if self.sem_botao else BOTAO_PT)
        botao = "" if self.sem_botao_publicar else BOTAO_PUBLICAR
        if self.dois_botoes_publicar:
            botao = BOTAO_PUBLICAR + BOTAO_PUBLICAR.replace('id="publicar"', 'id="publicar-extra"')
        if self.botao_publicar_desabilitado:
            botao = botao.replace("<button ", "<button disabled ")
        pagina = pagina.replace("__PUBLICAR__", botao)
        pagina = pagina.replace("__VISIBILIDADE__", self.visibilidade)
        pagina = pagina.replace("__DESCARTA__", _js(self.descarta_texto))
        pagina = pagina.replace("__IGNORA__", _js(self.ignora_primeiro_clique))
        pagina = pagina.replace("__ALTERA__", _js(self.altera_texto))
        return pagina.replace("__NAO_FECHA__", _js(self.caixa_nao_fecha))

    def iniciar(self):
        falso = self

        class Manipulador(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def _responder(self, codigo, corpo=b"", tipo="text/html; charset=utf-8", extra=None):
                self.send_response(codigo)
                self.send_header("Content-Type", tipo)
                self.send_header("Content-Length", str(len(corpo)))
                for chave, valor in (extra or {}).items():
                    self.send_header(chave, valor)
                self.end_headers()
                self.wfile.write(corpo)

            def do_GET(self):
                if self.path.startswith("/login"):
                    self._responder(200, "<html><body><h1>Entrar</h1></body></html>".encode("utf-8"))
                elif self.path.startswith("/feed"):
                    if falso.sessao_vencida:
                        self._responder(302, extra={"Location": "/login"})
                        return
                    self._responder(200, falso.pagina().encode("utf-8"))
                else:
                    self._responder(404)

            def do_POST(self):
                tamanho = int(self.headers.get("Content-Length", "0"))
                texto = self.rfile.read(tamanho).decode("utf-8")
                if self.path == "/digitado":
                    falso.digitados.append(texto)
                elif self.path == "/publicar":
                    falso.publicados.append(texto)
                self._responder(200, json.dumps({"ok": True}).encode("utf-8"), "application/json")

        self._servidor = ThreadingHTTPServer(("127.0.0.1", 0), Manipulador)
        threading.Thread(target=self._servidor.serve_forever, daemon=True).start()
        return self

    def parar(self):
        self._servidor.shutdown()
        self._servidor.server_close()
