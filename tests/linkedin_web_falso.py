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
  <div id="previa-area"></div>
  __MIDIA__
  <input id="arquivo" type="file" style="display:none">
  __PUBLICAR__
  __RELOGIO__
  <p id="resumo-caixa"></p>
  <button id="agendar" type="button" style="display:none">Agendar</button>
</div>
<div id="editor-midia" role="dialog" aria-label="Editor" style="display:none">
  <h2>Editor</h2>
  <button type="button">Texto alternativo</button>
  <button id="avancar" type="button">Avançar</button>
</div>
<div id="dialogo-agenda" role="dialog" aria-label="Agendar publicação" style="display:none">
  <h2>Agendar publicação</h2>
  <label for="data">Data*</label><input id="data" placeholder="dd/mm/aaaa">
  <label for="hora">Hora*</label><input id="hora">
  <p id="resumo"></p>
  <button type="button">Agendamento realizado (0)</button>
  <button type="button" id="voltar">Voltar</button>
  <button type="button" id="confirmar">Confirmar</button>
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
let anexo = '';
const midia = document.getElementById('midia');
const arquivo = document.getElementById('arquivo');
const modal = document.getElementById('editor-midia');
if (midia) midia.onclick = () => { arquivo.click(); };
arquivo.onchange = () => {
  if (arquivo.files.length) { anexo = arquivo.files[0].name; modal.style.display = 'block'; }
};
document.getElementById('avancar').onclick = () => {
  modal.style.display = 'none';
  if (!__SEM_PREVIA__) {
    document.getElementById('previa-area').innerHTML =
      '<img alt="previa" width="40" height="40" src="data:image/gif;base64,R0lGODlhAQABAAAAACw=">';
  }
};
const resumoErrado = __RESUMO_ERRADO__;
const agendarNaoFecha = __AGENDAR_NAO_FECHA__;
const dialogoAgenda = document.getElementById('dialogo-agenda');
const campoData = document.getElementById('data');
const campoHora = document.getElementById('hora');
const textoResumo = () => {
  const [dia, mes, ano] = campoData.value.split('/').map(Number);
  const [hora, minuto] = campoHora.value.split(':').map(Number);
  if (!dia || !mes || !ano || isNaN(hora) || isNaN(minuto)) { return ''; }
  const semana = ['dom.', 'seg.', 'ter.', 'qua.', 'qui.', 'sex.', 's\\u00e1b.'][new Date(ano, mes - 1, dia).getDay()];
  const meses = ['jan.', 'fev.', 'mar.', 'abr.', 'mai.', 'jun.', 'jul.', 'ago.', 'set.', 'out.', 'nov.', 'dez.'];
  const horaMostrada = resumoErrado ? (hora + 1) % 24 : hora;
  const dois = (n) => String(n).padStart(2, '0');
  return 'Publica\\u00e7\\u00e3o em ' + semana + ', ' + dia + ' de ' + meses[mes - 1] + ', ' + dois(horaMostrada) + ':' + dois(minuto);
};
const relogio = document.getElementById('relogio');
if (relogio) relogio.onclick = (e) => { e.preventDefault(); dialogoAgenda.style.display = 'block'; };
const atualizarResumo = () => { document.getElementById('resumo').innerText = textoResumo(); };
campoData.addEventListener('input', atualizarResumo);
let digitacoesDaHora = 0;
campoHora.addEventListener('input', () => {
  digitacoesDaHora += 1;
  // Defeito de proposito: na primeira vez o campo da hora volta ao valor padrao, como no site real
  if (__IGNORA_PRIMEIRA_HORA__ && digitacoesDaHora === 1) { campoHora.value = '23:45'; }
  atualizarResumo();
});
document.getElementById('confirmar').onclick = () => {
  document.getElementById('resumo-caixa').innerText = textoResumo();
  document.getElementById('resumo').innerText = '';
  dialogoAgenda.style.display = 'none';
  document.getElementById('publicar').style.display = 'none';
  document.getElementById('agendar').style.display = 'inline';
};
document.getElementById('agendar').onclick = () => {
  fetch('/agendar', {method: 'POST', headers: {'X-Anexo': anexo},
    body: JSON.stringify({texto: editor.innerText, data: campoData.value, hora: campoHora.value})});
  if (agendarNaoFecha) { return; }
  caixa.style.display = 'none';
};
const publicar = document.getElementById('publicar');
if (publicar) publicar.onclick = () => {
  fetch('/publicar', {method: 'POST', headers: {'X-Anexo': anexo}, body: editor.innerText});
  if (naoFecha) { return; }
  caixa.style.display = 'none';
  document.getElementById('aviso').innerHTML =
    '<a href="/feed/update/urn:li:activity:7000000000000000001/">Ver publica\\u00e7\\u00e3o</a>';
};
</script>
</body></html>"""

BOTAO_PT = '<button id="abrir" type="button">Começar publicação</button>'
BOTAO_PUBLICAR = '<button id="publicar" type="button">Publicar</button>'
BOTAO_MIDIA = '<button id="midia" type="button">Mídia</button>'
# O relogio do LinkedIn e um link, com o nome "Agendamento realizado"
LINK_RELOGIO = '<a id="relogio" href="#" aria-label="Agendamento realizado"><svg data-test-icon="clock-medium" width="16" height="16"></svg></a>'
# Com posts ja agendados, o nome do link ganha o contador, como no site real: "Agendamento realizado (1)"
LINK_RELOGIO_COM_CONTAGEM = '<a id="relogio" href="#" aria-label="Agendamento realizado (__N__)"><svg data-test-icon="clock-medium" width="16" height="16"></svg></a>'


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
        self.sem_relogio = False
        self.resumo_errado = False
        self.ignora_primeira_hora = False
        self.agendar_nao_fecha = False
        self.agendados = []
        self.sem_botao_midia = False
        self.previa_nao_aparece = False
        self.anexos_publicados = []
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
        pagina = pagina.replace("__MIDIA__", "" if self.sem_botao_midia else BOTAO_MIDIA)
        relogio = LINK_RELOGIO if not self.agendados else LINK_RELOGIO_COM_CONTAGEM.replace("__N__", str(len(self.agendados)))
        pagina = pagina.replace("__RELOGIO__", "" if self.sem_relogio else relogio)
        pagina = pagina.replace("__RESUMO_ERRADO__", _js(self.resumo_errado))
        pagina = pagina.replace("__IGNORA_PRIMEIRA_HORA__", _js(self.ignora_primeira_hora))
        pagina = pagina.replace("__AGENDAR_NAO_FECHA__", _js(self.agendar_nao_fecha))
        pagina = pagina.replace("__SEM_PREVIA__", _js(self.previa_nao_aparece))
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
                elif self.path == "/agendar":
                    dados = json.loads(texto)
                    dados["anexo"] = self.headers.get("X-Anexo", "")
                    falso.agendados.append(dados)
                elif self.path == "/publicar":
                    falso.publicados.append(texto)
                    falso.anexos_publicados.append(self.headers.get("X-Anexo", ""))
                self._responder(200, json.dumps({"ok": True}).encode("utf-8"), "application/json")

        self._servidor = ThreadingHTTPServer(("127.0.0.1", 0), Manipulador)
        threading.Thread(target=self._servidor.serve_forever, daemon=True).start()
        return self

    def parar(self):
        self._servidor.shutdown()
        self._servidor.server_close()
