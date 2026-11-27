"""Site do LinkedIn de mentira para os testes do navegador.

Tem o botao 'Comecar um post', uma caixa de texto e o botao 'Publicar'. Registra o que foi digitado
e cada clique em Publicar, para provar o que o plugin fez e o que NAO fez.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAGINA = """<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8"><title>Feed</title></head>
<body>
<h1>Feed</h1>
__BOTAO__
<div id="caixa" role="dialog" aria-label="Criar um post" style="display:none">
  <div id="editor" role="textbox" contenteditable="true" aria-label="Editor de texto"></div>
  <button id="publicar" type="button">Publicar</button>
</div>
<script>
const caixa = document.getElementById('caixa');
const editor = document.getElementById('editor');
const abrir = document.getElementById('abrir');
const ignora = __IGNORA__;
let cliques = 0;
if (abrir) abrir.onclick = () => {
  cliques += 1;
  if (ignora && cliques === 1) { return; }
  caixa.style.display = 'block';
};
const descarta = __DESCARTA__;
editor.addEventListener('input', () => {
  fetch('/digitado', {method: 'POST', body: editor.innerText});
  if (descarta) { editor.innerText = ''; }
});
document.getElementById('publicar').onclick = () => {
  fetch('/publicar', {method: 'POST', body: editor.innerText});
};
</script>
</body></html>"""

BOTAO_PT = '<button id="abrir" type="button">Começar publicação</button>'


class LinkedInWebFalso:
    def __init__(self):
        self.sessao_vencida = False
        self.sem_botao = False
        self.descarta_texto = False
        self.ignora_primeiro_clique = False
        self.digitados = []
        self.publicados = []
        self._servidor = None

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self._servidor.server_address[1]}"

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
                    botao = "" if falso.sem_botao else BOTAO_PT
                    pagina = PAGINA.replace("__BOTAO__", botao)
                    pagina = pagina.replace("__DESCARTA__", "true" if falso.descarta_texto else "false")
                    pagina = pagina.replace("__IGNORA__", "true" if falso.ignora_primeiro_clique else "false")
                    self._responder(200, pagina.encode("utf-8"))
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
