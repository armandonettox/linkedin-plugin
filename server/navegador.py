"""Backend opcional por navegador (Playwright). Desligado por padrao.

So e usado com LINKEDIN_BACKEND=browser e LINKEDIN_ALLOW_BROWSER=1.
Automatizar o site pode violar os termos do LinkedIn e levar a restricao da conta.

Como funciona o login: o plugin abre uma janela de navegador com um perfil proprio, so dele
(pasta browser-profile dentro da pasta de dados). A PESSOA entra no LinkedIn nessa janela, e a
sessao fica no perfil. O agente nunca ve a senha nem os cookies: este modulo so confere que o
cookie de sessao existe, sem ler o valor.

O perfil guarda a sessao da conta, como o token da API: fica fora do repositorio e ninguem o le.
"""

import argparse
import json
import os
import re
import shutil
import sys
import time
import unicodedata
from datetime import datetime, timedelta, timezone

import seguranca
from erros import (
    ErroDePagina,
    ErroDoPlugin,
    NavegadorIndisponivel,
    PublicacaoIncerta,
    PublicadorIndisponivel,
    TipoNaoSuportado,
)

ENDERECO_WEB = "https://www.linkedin.com"
ENDERECO_LOGIN = ENDERECO_WEB + "/login"
COOKIE_DE_SESSAO = "li_at"
TEMPO_PADRAO = 300
INTERVALO = 2
CANAL_PADRAO = "chrome"
# Quanto esperar por um botao ou caixa da pagina antes de dizer que ela mudou
ESPERA_DA_PAGINA_MS = 30000
TENTATIVAS_DE_ESCRITA = 3
TENTATIVAS_DE_CLIQUE = 3
# Pausa depois de abrir o feed, para a pagina terminar de montar antes do primeiro clique
PAUSA_DO_FEED_MS = 4000
TIPOS_NO_NAVEGADOR = ("text", "link", "image")
# Enderecos para onde o LinkedIn manda quem nao esta logado
ENDERECOS_SEM_LOGIN = ("/login", "/authwall", "/checkpoint", "/uas/")
# Rotulos do botao que abre a caixa de post, em portugues e em ingles
BOTAO_DE_POST = re.compile(r"come[cç]ar (um |uma )?(post|publica[cç][aã]o)|start a post", re.I)
# Botao de enviar o post, com o nome inteiro (nao confundir com "Post to Anyone").
# Estes dois padroes vao para o Playwright, que os repassa ao navegador como regex de JavaScript:
# la \A e \Z nao existem, entao usam ^ e $ (o nome acessivel de um botao nao tem quebra de linha).
BOTAO_PUBLICAR = re.compile(r"^(publicar|post)$", re.I)
# Botao que mostra quem pode ver o post, e os rotulos que significam "qualquer pessoa"
BOTAO_DE_VISIBILIDADE = re.compile(r"^(post to|publicar para|publicar em)\b", re.I)
VISIBILIDADE_PUBLICA = re.compile(r"\b(anyone|qualquer pessoa|qualquer um)\b", re.I)
# Anexar imagem: o botao Midia abre o seletor de arquivo, e o editor de imagem pede Avancar
BOTAO_DE_MIDIA = re.compile(r"^(m[ií]dia|add media|media)$", re.I)
BOTAO_AVANCAR = re.compile(r"^(avan[cç]ar|next)$", re.I)
# Conta as imagens dentro das caixas de dialogo visiveis (a previa do anexo aparece na caixa do post)
JS_IMAGENS_NOS_DIALOGOS = """() => [...document.querySelectorAll('dialog[open], [role=dialog]')]
    .filter(e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; })
    .reduce((total, d) => total + d.querySelectorAll('img').length, 0)"""
# Agendar pelo proprio LinkedIn: o relogio ao lado de Publicar e um LINK (nao um botao) cujo nome, no site
# em portugues, e "Agendamento realizado". Estes padroes tambem vao para o Playwright (regex de JavaScript).
# Com posts ja agendados, o nome do relogio ganha o contador: "Agendamento realizado (1)".
LINK_DO_RELOGIO = re.compile(r"^(agendamento realizado( \(\d+\))?|agendar publica[cç][aã]o|schedule post)$", re.I)
BOTAO_CONFIRMAR = re.compile(r"^(confirmar|confirm)$", re.I)
BOTAO_AGENDAR = re.compile(r"^(agendar|schedule)$", re.I)
PLACEHOLDER_DA_DATA = "dd/mm/aaaa"
TEXTO_DO_RESUMO = re.compile(r"publica[cç][aã]o em ", re.I)
# Linha de resumo do site, por exemplo "Publicacao em ter., 1 de dez., 08:30"
RESUMO_DA_AGENDA = re.compile(
    r"publica[cç][aã]o em (?P<semana>[^,]+), (?P<dia>\d{1,2}) de (?P<mes>[^.,]+)\.?, (?P<hora>\d{1,2}):(?P<minuto>\d{2})",
    re.I,
)
MESES_ABREVIADOS = ("jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez")
DIAS_ABREVIADOS = ("seg", "ter", "qua", "qui", "sex", "sab", "dom")
# O LinkedIn recusa horario perto demais; a fila tambem exige esta folga
ANTECEDENCIA_MINIMA_MINUTOS = 30
# Aviso que o site mostra depois de publicar, com o link do post
LINK_DA_PUBLICACAO = re.compile(r"ver publica|view post", re.I)
URN_NO_LINK = re.compile(r"urn:li:[A-Za-z]+:\d+")
MENSAGEM_INCERTA_AGENDA = (
    "o clique em Agendar foi feito, mas o plugin nao conseguiu confirmar o resultado; o post pode ter sido "
    "agendado. Confira a lista de posts agendados no LinkedIn (o relogio ao lado de Publicar) antes de tentar de novo."
)
MENSAGEM_INCERTA = (
    "o clique em Publicar foi feito, mas o plugin nao conseguiu confirmar o resultado; o post pode ter sido "
    "publicado. Confira no LinkedIn antes de tentar de novo."
)

AVISO = (
    "Aviso: automatizar o site do LinkedIn pode violar os termos de uso e levar a restricao da conta. "
    "A API oficial e o caminho seguro."
)


class ErroDeLoginNavegador(PublicadorIndisponivel):
    """O login no navegador nao foi concluido (tempo esgotado ou janela fechada)."""


MENSAGEM_JANELA_FECHADA = (
    "a janela do navegador foi fechada antes de a tarefa terminar; rode de novo e nao feche a janela "
    "ate o plugin avisar que acabou"
)


def pasta_do_perfil():
    return seguranca.pasta_de_dados() / "browser-profile"


def caminho_marcador():
    # Guarda so a data do login; nunca cookie, token ou nome de usuario
    return seguranca.pasta_de_dados() / "browser-session.json"


def canal_do_navegador() -> str:
    """chrome (o Chrome instalado, padrao) ou chromium (o que o Playwright baixa)."""
    valor = os.environ.get("LINKEDIN_BROWSER_CHANNEL", CANAL_PADRAO).strip().lower()
    return valor if valor in ("chrome", "chromium", "msedge") else CANAL_PADRAO


def endereco_web() -> str:
    """Site do LinkedIn. LINKEDIN_WEB_BASE_URL aponta para um LinkedIn de mentira nos testes."""
    return (os.environ.get("LINKEDIN_WEB_BASE_URL", "").strip() or ENDERECO_WEB).rstrip("/")


def exigir_liberacao() -> None:
    if not seguranca.navegador_liberado():
        raise NavegadorIndisponivel(
            "o backend de navegador esta desligado; para ligar use LINKEDIN_ALLOW_BROWSER=1. " + AVISO
        )


class SessaoPlaywright:
    """Janela de navegador com o perfil do plugin. Importa o Playwright so quando usada."""

    def __init__(self, pasta_perfil, canal: str, escondido: bool = False):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as erro:
            raise NavegadorIndisponivel(
                "o Playwright nao esta instalado; rode: uv sync --project server --extra browser"
            ) from erro
        self._playwright = sync_playwright().start()
        opcoes = {"user_data_dir": str(pasta_perfil), "headless": escondido, "no_viewport": True}
        if canal != "chromium":
            opcoes["channel"] = canal
        try:
            self._contexto = self._playwright.chromium.launch_persistent_context(**opcoes)
        except Exception as erro:
            self._playwright.stop()
            raise NavegadorIndisponivel(
                f"nao foi possivel abrir o navegador ({canal}); instale o Chrome ou use "
                "LINKEDIN_BROWSER_CHANNEL=chromium depois de rodar: playwright install chromium"
            ) from erro
        self._pagina = self._contexto.pages[0] if self._contexto.pages else self._contexto.new_page()
        # Toda acao da pagina falha em vez de esperar sem limite
        self._pagina.set_default_timeout(ESPERA_DA_PAGINA_MS)

    def abrir(self, endereco: str) -> None:
        try:
            self._pagina.goto(endereco)
        except Exception as erro:
            raise ErroDeLoginNavegador(MENSAGEM_JANELA_FECHADA) from erro

    def logado(self) -> bool:
        # So confere se o cookie existe; o valor nunca e lido
        try:
            cookies = self._contexto.cookies(endereco_web())
        except Exception as erro:
            # A janela foi fechada (ou o navegador caiu) no meio do login
            raise ErroDeLoginNavegador(MENSAGEM_JANELA_FECHADA) from erro
        return any(c.get("name") == COOKIE_DE_SESSAO for c in cookies)

    def _esperar(self, descricao: str, acao):
        """Roda uma acao da pagina. Se falhar, diz o que faltou em vez de mostrar o erro tecnico."""
        if self._pagina.is_closed():
            raise ErroDeLoginNavegador(MENSAGEM_JANELA_FECHADA)
        try:
            return acao()
        except Exception as erro:
            if self._pagina.is_closed():
                raise ErroDeLoginNavegador(MENSAGEM_JANELA_FECHADA) from erro
            motivo = (str(erro).strip().splitlines() or [type(erro).__name__])[0][:150]
            raise ErroDePagina(
                f"nao achei {descricao} na pagina do LinkedIn; ela pode ter mudado ({motivo}). "
                "Nada foi publicado."
            ) from erro

    def abrir_feed(self) -> None:
        """Vai para o feed. Se o LinkedIn mandar para o login, a sessao venceu."""
        self._esperar("o feed", lambda: self._pagina.goto(endereco_web() + "/feed/", wait_until="domcontentloaded"))
        if any(parte in self._pagina.url for parte in ENDERECOS_SEM_LOGIN):
            raise ErroDeLoginNavegador(
                "a sessao do LinkedIn venceu ou pede verificacao; rode o login do navegador de novo"
            )
        self._pagina.wait_for_timeout(PAUSA_DO_FEED_MS)

    def abrir_caixa_de_post(self) -> None:
        """Clica em 'Comecar um post' e espera a caixa de texto aparecer. Procura pelo texto visivel."""
        botao = self._pagina.get_by_role("button", name=BOTAO_DE_POST).first
        # O editor do post e um campo editavel com papel textbox; a busca do site e um input comum
        self._editor = self._pagina.locator('[role="textbox"][contenteditable="true"]').first
        # Logo depois de carregar, o botao existe mas pode ainda nao responder ao clique: clica de novo
        for tentativa in range(TENTATIVAS_DE_CLIQUE):
            self._esperar("o botao de comecar um post", lambda: botao.click(timeout=ESPERA_DA_PAGINA_MS))
            try:
                self._esperar(
                    "a caixa de texto do post", lambda: self._editor.wait_for(timeout=ESPERA_DA_PAGINA_MS // 3)
                )
                return
            except ErroDePagina:
                if tentativa == TENTATIVAS_DE_CLIQUE - 1:
                    raise
                self._pagina.wait_for_timeout(1000)

    def _digitar(self, texto: str) -> None:
        """Limpa a caixa e digita linha por linha, com Enter entre elas, para manter os paragrafos."""
        teclado = self._pagina.keyboard
        teclado.press("ControlOrMeta+A")
        teclado.press("Delete")
        for numero, linha in enumerate(texto.split("\n")):
            if numero:
                teclado.press("Enter")
            if linha:
                teclado.insert_text(linha)

    def conferir_texto(self, texto: str) -> None:
        """Compara o texto da caixa com o que deveria estar, linha a linha. Nao altera nada."""
        escrito = self._esperar("o texto na caixa", lambda: self._editor.inner_text())
        esperado = [linha.strip() for linha in texto.split("\n") if linha.strip()]
        achado = [linha.strip() for linha in escrito.split("\n") if linha.strip()]
        if achado != esperado:
            raise ErroDePagina("o texto nao apareceu na caixa do post como esperado. Nada foi publicado.")

    def escrever(self, texto: str) -> None:
        """Escreve o texto na caixa e confere que ele ficou igual. Nao clica em Publicar."""
        # O editor pode ainda estar se montando logo depois de abrir: tenta de novo (nada e enviado)
        ultimo = None
        for _tentativa in range(TENTATIVAS_DE_ESCRITA):
            try:
                self._esperar("a caixa de texto do post", lambda: self._editor.click(timeout=ESPERA_DA_PAGINA_MS // 3))
                self._esperar("a caixa de texto do post", lambda: self._digitar(texto))
                self.conferir_texto(texto)
                return
            except ErroDePagina as erro:
                ultimo = erro
            self._pagina.wait_for_timeout(1000)
        raise ultimo

    def _contar_imagens(self) -> int:
        return self._esperar("a caixa do post", lambda: self._pagina.evaluate(JS_IMAGENS_NOS_DIALOGOS))

    def anexar_imagem(self, caminho: str) -> None:
        """Anexa a imagem pelo botao Midia e confere que a previa apareceu. Nao clica em Publicar."""
        antes = self._contar_imagens()
        botao = self._pagina.get_by_role("button", name=BOTAO_DE_MIDIA)

        def escolher_arquivo():
            with self._pagina.expect_file_chooser(timeout=ESPERA_DA_PAGINA_MS // 3) as escolha:
                botao.first.click()
            escolha.value.set_files(caminho)

        self._esperar("o botao de midia", escolher_arquivo)
        avancar = self._pagina.get_by_role("button", name=BOTAO_AVANCAR)
        self._esperar("o botao Avancar do editor de imagem", lambda: avancar.first.click(timeout=ESPERA_DA_PAGINA_MS))
        self._esperar("o fim do editor de imagem", lambda: avancar.first.wait_for(state="hidden", timeout=ESPERA_DA_PAGINA_MS))
        # A previa pode levar um instante para aparecer na caixa do post
        for _tentativa in range(10):
            if self._contar_imagens() > antes:
                return
            self._pagina.wait_for_timeout(500)
        raise ErroDePagina("a imagem nao apareceu na caixa do post como esperado. Nada foi publicado.")

    def confirmar_visibilidade_publica(self) -> None:
        """Confere que o post sera visivel para qualquer pessoa. Sem certeza, nao segue."""
        botao = self._pagina.get_by_role("button", name=BOTAO_DE_VISIBILIDADE)
        rotulo = self._esperar("o botao de quem pode ver o post", lambda: botao.first.get_attribute("aria-label") or botao.first.inner_text())
        if not VISIBILIDADE_PUBLICA.search(rotulo or ""):
            raise ErroDePagina("o post nao esta configurado como publico para qualquer pessoa. Nada foi publicado.")

    def localizar_botao_publicar(self):
        """Devolve o botao Publicar, que precisa ser um so, visivel e habilitado."""
        botao = self._pagina.get_by_role("button", name=BOTAO_PUBLICAR)
        quantidade = self._esperar("o botao Publicar", lambda: botao.count())
        if quantidade != 1:
            raise ErroDePagina(f"achei {quantidade} botoes Publicar em vez de um so. Nada foi publicado.")
        if not self._esperar("o botao Publicar", lambda: botao.is_enabled()):
            raise ErroDePagina("o botao Publicar esta desabilitado. Nada foi publicado.")
        return botao

    def clicar_publicar(self) -> dict:
        """Clica em Publicar UMA vez. Depois do clique qualquer duvida e resultado incerto, nunca repete."""
        botao = self.localizar_botao_publicar()
        try:
            botao.click(timeout=ESPERA_DA_PAGINA_MS // 3)
            self._editor.wait_for(state="hidden", timeout=ESPERA_DA_PAGINA_MS)
        except Exception as erro:
            raise PublicacaoIncerta(MENSAGEM_INCERTA) from erro
        return self._ler_link_da_publicacao()

    def _ler_link_da_publicacao(self) -> dict:
        """Tenta achar o link do post no aviso que o site mostra. Se nao achar, o post saiu mesmo assim."""
        try:
            link = self._pagina.get_by_role("link", name=LINK_DA_PUBLICACAO).first
            href = link.get_attribute("href", timeout=8000) or ""
        except Exception:
            return {"urn": "", "url": ""}
        achado = URN_NO_LINK.search(href)
        if not href.startswith(("/", endereco_web())) or not achado:
            return {"urn": "", "url": ""}
        endereco = href if href.startswith("http") else endereco_web() + href
        return {"urn": achado.group(0), "url": endereco.split("?")[0]}

    def _ler_resumo_da_agenda(self) -> str:
        resumo = self._pagina.get_by_text(TEXTO_DO_RESUMO).first
        return self._esperar("a linha com a data do agendamento", lambda: resumo.inner_text())

    def definir_agendamento(self, quando) -> None:
        """Abre o relogio, digita data e hora e confirma. So segue se a linha de resumo do site bater.

        `quando` e a hora local de quem usa o navegador. Nada e agendado aqui: o clique final fica em
        clicar_agendar().
        """
        # So dentro da caixa de post: links com nome numerico existem fora dela
        relogio = self._pagina.locator("dialog[open], [role=dialog]").get_by_role("link", name=LINK_DO_RELOGIO)
        quantidade = self._esperar("o relogio de agendar", lambda: relogio.count())
        if quantidade != 1:
            raise ErroDePagina(f"achei {quantidade} relogios de agendar em vez de um so. Nada foi agendado.")
        self._esperar("o relogio de agendar", lambda: relogio.first.click(timeout=ESPERA_DA_PAGINA_MS // 3))
        campo_data = self._pagina.locator(f'input[placeholder="{PLACEHOLDER_DA_DATA}"]').first
        self._esperar("o campo de data", lambda: campo_data.wait_for(timeout=ESPERA_DA_PAGINA_MS // 3))
        campos = self._pagina.locator("dialog[open] input, [role=dialog] input").filter(visible=True)
        campo_hora = campos.nth(1)
        teclado = self._pagina.keyboard
        # O campo da hora as vezes nao pega o que foi digitado e fica no valor padrao: digita de novo e so
        # segue quando a linha de resumo do site mostrar exatamente a data e a hora pedidas
        ultimo = None
        for _tentativa in range(TENTATIVAS_DE_ESCRITA):
            for campo, valor in ((campo_data, quando.strftime("%d/%m/%Y")), (campo_hora, quando.strftime("%H:%M"))):
                self._esperar("o campo de data e hora", lambda: campo.click(timeout=ESPERA_DA_PAGINA_MS // 3))
                teclado.press("ControlOrMeta+A")
                teclado.insert_text(valor)
                teclado.press("Tab")
                self._pagina.wait_for_timeout(600)
            self._pagina.wait_for_timeout(600)
            try:
                self._conferir_resumo(quando)
                ultimo = None
                break
            except ErroDePagina as erro:
                ultimo = erro
        if ultimo:
            raise ultimo
        self._fechar_lista_de_horario()
        confirmar = self._pagina.get_by_role("button", name=BOTAO_CONFIRMAR)
        self._esperar("o botao Confirmar do agendamento", lambda: confirmar.first.click(timeout=ESPERA_DA_PAGINA_MS // 3))
        self._esperar("o fim da janela de agendar", lambda: confirmar.first.wait_for(state="hidden", timeout=ESPERA_DA_PAGINA_MS))
        self._pagina.wait_for_timeout(500)
        self._conferir_resumo(quando)

    def _fechar_lista_de_horario(self) -> None:
        """Fecha a lista de sugestao de horario, que fica flutuando por cima do botao Confirmar.

        Tab e Enter deixam essa lista aberta; so clicar na opcao ja marcada (a que o site
        selecionou sozinho ao digitar) a fecha de verdade. Sem isso o clique em Confirmar
        trava esperando o botao ficar livre de sobreposicao.
        """
        opcao = self._pagina.locator('[role="menu"] [role="menuitemradio"][aria-checked="true"]')
        if opcao.count():
            try:
                opcao.first.click(timeout=2000)
            except Exception:
                pass

    def _conferir_resumo(self, quando) -> None:
        resumo = self._ler_resumo_da_agenda()
        achado = RESUMO_DA_AGENDA.search(resumo)
        if not achado:
            raise ErroDePagina("nao consegui ler a data do agendamento na tela do LinkedIn. Nada foi agendado.")
        semana = unicodedata.normalize("NFD", achado.group("semana")).encode("ascii", "ignore").decode().lower()[:3]
        mes = unicodedata.normalize("NFD", achado.group("mes")).encode("ascii", "ignore").decode().lower()[:3]
        confere = (
            semana == DIAS_ABREVIADOS[quando.weekday()]
            and int(achado.group("dia")) == quando.day
            and mes == MESES_ABREVIADOS[quando.month - 1]
            and int(achado.group("hora")) == quando.hour
            and int(achado.group("minuto")) == quando.minute
        )
        if not confere:
            raise ErroDePagina(
                f"a data que o LinkedIn mostra ({' '.join(resumo.split())[:60]}) nao e a pedida. Nada foi agendado."
            )

    def localizar_botao_agendar(self):
        """Devolve o botao final Agendar, que precisa ser um so, visivel e habilitado."""
        botao = self._pagina.get_by_role("button", name=BOTAO_AGENDAR)
        quantidade = self._esperar("o botao Agendar", lambda: botao.count())
        if quantidade != 1:
            raise ErroDePagina(f"achei {quantidade} botoes Agendar em vez de um so. Nada foi agendado.")
        if not self._esperar("o botao Agendar", lambda: botao.is_enabled()):
            raise ErroDePagina("o botao Agendar esta desabilitado. Nada foi agendado.")
        return botao

    def clicar_agendar(self) -> dict:
        """Clica em Agendar UMA vez. Depois do clique qualquer duvida e resultado incerto, nunca repete."""
        botao = self.localizar_botao_agendar()
        try:
            botao.click(timeout=ESPERA_DA_PAGINA_MS // 3)
            self._editor.wait_for(state="hidden", timeout=ESPERA_DA_PAGINA_MS)
        except Exception as erro:
            raise PublicacaoIncerta(MENSAGEM_INCERTA_AGENDA) from erro
        return {"agendado": True}

    def esperar_ate_fechar(self, tempo: int) -> None:
        """Deixa a janela aberta para a pessoa conferir, ate ela fechar ou o tempo acabar."""
        try:
            self._pagina.wait_for_event("close", timeout=tempo * 1000)
        except Exception:
            pass

    def fechar(self) -> None:
        # Fechar uma janela que a pessoa ja fechou nao e erro
        try:
            self._contexto.close()
        except Exception:
            pass
        try:
            self._playwright.stop()
        except Exception:
            pass


def abrir_sessao(escondido: bool = False):
    """Abre o navegador com o perfil do plugin. Os testes trocam esta funcao por uma falsa."""
    exigir_liberacao()
    pasta = pasta_do_perfil()
    pasta.mkdir(parents=True, exist_ok=True)
    return SessaoPlaywright(pasta, canal_do_navegador(), escondido)


def _salvar_marcador() -> str:
    quando = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    caminho = caminho_marcador()
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps({"login_em": quando}), encoding="utf-8")
    return quando


def login(tempo: int = TEMPO_PADRAO, abrir=None, dormir=time.sleep) -> dict:
    """Abre a janela do LinkedIn e espera a PESSOA entrar. Devolve so a data, nunca cookies."""
    exigir_liberacao()
    sessao = (abrir or abrir_sessao)()
    try:
        sessao.abrir(endereco_web() + "/login")
        limite = time.monotonic() + tempo
        while time.monotonic() < limite:
            if sessao.logado():
                return {"logado": True, "login_em": _salvar_marcador()}
            dormir(INTERVALO)
    finally:
        sessao.fechar()
    raise ErroDeLoginNavegador("o login no navegador nao foi concluido a tempo; tente de novo")


def texto_do_post(rascunho: dict) -> str:
    """Texto que vai na caixa do site. Texto, link e imagem; o link vai no fim do texto."""
    tipo = rascunho.get("kind")
    if tipo not in TIPOS_NO_NAVEGADOR:
        raise TipoNaoSuportado(f"o tipo {tipo} ainda nao e publicado pelo navegador nesta versao")
    texto = seguranca.validar_texto(rascunho.get("text", ""))
    if tipo == "link":
        texto = f"{texto}\n\n{rascunho['link']}"
    return texto


def imagem_do_post(rascunho: dict) -> str:
    """Caminho da imagem do rascunho, conferido de novo contra a pasta de midia. Vazio se nao ha imagem."""
    if rascunho.get("kind") != "image":
        return ""
    import fila

    return fila.validar_midia("image", rascunho.get("media_path", ""))


def horario_local(quando, agora=None):
    """Converte para o fuso do computador (o que o navegador usa) e exige folga de antecedencia."""
    if not isinstance(quando, datetime) or quando.tzinfo is None:
        raise ValueError("o horario do agendamento precisa ter fuso (por exemplo -03:00)")
    agora = agora or datetime.now(timezone.utc)
    if quando <= agora + timedelta(minutes=ANTECEDENCIA_MINIMA_MINUTOS):
        raise ValueError(f"o horario precisa estar pelo menos {ANTECEDENCIA_MINIMA_MINUTOS} minutos no futuro")
    return quando.astimezone()


def ensaio(rascunho: dict, tempo: int = TEMPO_PADRAO, abrir=None, quando=None) -> dict:
    """Escreve o post na caixa do LinkedIn e PARA: nunca clica em Publicar nem em Agendar.

    Com `quando`, tambem preenche e confirma a data e a hora do agendamento (o botao final Agendar so e
    localizado, nunca clicado). A janela fica aberta para a pessoa conferir. Ao fechar a janela, o
    rascunho do site e descartado.
    """
    exigir_liberacao()
    texto = texto_do_post(rascunho)
    imagem = imagem_do_post(rascunho)
    local = horario_local(quando) if quando else None
    sessao = (abrir or abrir_sessao)()
    try:
        sessao.abrir_feed()
        sessao.abrir_caixa_de_post()
        sessao.escrever(texto)
        if imagem:
            sessao.anexar_imagem(imagem)
            sessao.conferir_texto(texto)
        # Confere o que a publicacao conferiria, sem clicar: assim o ensaio prova que o botao existe
        sessao.confirmar_visibilidade_publica()
        sessao.localizar_botao_publicar()
        if local:
            sessao.definir_agendamento(local)
            sessao.localizar_botao_agendar()
        sessao.esperar_ate_fechar(tempo)
    finally:
        sessao.fechar()
    return {
        "ensaio": True,
        "publicado": False,
        "agendado": False,
        "caracteres": len(texto),
        "visibilidade_publica": True,
        "botao_publicar_pronto": True,
        "imagem_anexada": bool(imagem),
        "agendamento_conferido": bool(local),
    }


def agendar(rascunho: dict, quando, abrir=None, agora=None) -> dict:
    """Agenda um post de texto, link ou imagem pelo relogio do proprio LinkedIn. Devolve {"agendado", "para"}.

    O LinkedIn guarda o agendamento e publica no horario, mesmo com o computador desligado; a pessoa ve e
    cancela na lista de agendados do site. Trava de seguranca igual a de publicar: tudo que pode falhar sem
    enviar nada (pagina, texto, imagem, visibilidade, data lida na tela) vem ANTES do unico clique em
    Agendar, e depois dele qualquer duvida vira PublicacaoIncerta, sem repetir.
    """
    exigir_liberacao()
    texto = texto_do_post(rascunho)
    imagem = imagem_do_post(rascunho)
    local = horario_local(quando, agora)
    sessao = (abrir or abrir_sessao)()
    try:
        sessao.abrir_feed()
        sessao.abrir_caixa_de_post()
        sessao.escrever(texto)
        if imagem:
            sessao.anexar_imagem(imagem)
        sessao.confirmar_visibilidade_publica()
        sessao.conferir_texto(texto)
        sessao.definir_agendamento(local)
        sessao.conferir_texto(texto)
        sessao.clicar_agendar()
        return {"agendado": True, "para": quando.isoformat()}
    finally:
        sessao.fechar()


def publicar(rascunho: dict, abrir=None) -> dict:
    """Publica um post de texto ou de link pelo site do LinkedIn. Devolve {"urn", "url"}.

    Trava de seguranca: tudo que pode falhar sem enviar nada (pagina, texto, visibilidade, botao) vem
    ANTES do unico clique em Publicar. Depois do clique, qualquer duvida vira PublicacaoIncerta e o
    post nao e repetido (a fila manda para failed/).
    """
    exigir_liberacao()
    texto = texto_do_post(rascunho)
    imagem = imagem_do_post(rascunho)
    sessao = (abrir or abrir_sessao)()
    try:
        sessao.abrir_feed()
        sessao.abrir_caixa_de_post()
        sessao.escrever(texto)
        if imagem:
            sessao.anexar_imagem(imagem)
        sessao.confirmar_visibilidade_publica()
        sessao.conferir_texto(texto)
        return sessao.clicar_publicar()
    finally:
        sessao.fechar()


def status() -> dict:
    """Diz se ha sessao salva. Nao abre o navegador: a validade real so se confirma ao publicar."""
    try:
        dados = json.loads(caminho_marcador().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        dados = {}
    if not dados.get("login_em") or not pasta_do_perfil().is_dir():
        return {"logado": False, "backend": "browser"}
    return {"logado": True, "backend": "browser", "login_em": dados["login_em"]}


def _e_atalho(pasta) -> bool:
    """Atalho de pasta (symlink ou, no Windows, juncao) leva para fora da pasta de dados."""
    juncao = getattr(pasta, "is_junction", lambda: False)()
    return pasta.is_symlink() or juncao


def logout() -> dict:
    """Apaga o perfil do navegador e o marcador. Nao segue atalho: so apaga a pasta de verdade."""
    pasta = pasta_do_perfil()
    removido = False
    if pasta.is_dir() and not _e_atalho(pasta):
        shutil.rmtree(pasta, ignore_errors=True)
        removido = not pasta.exists()
    try:
        caminho_marcador().unlink()
    except OSError:
        pass
    return {"removido": removido}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="navegador.py", description="Login por navegador do linkedin-plugin")
    parser.add_argument("comando", choices=("login", "status", "logout", "ensaio"))
    parser.add_argument("--tempo", type=int, default=TEMPO_PADRAO, help="segundos de espera (login ou ensaio)")
    parser.add_argument("--texto", help="ensaio: texto do post, sem criar rascunho")
    parser.add_argument("--rascunho", help="ensaio: id de um rascunho existente")
    parser.add_argument("--quando", help="ensaio: data e hora com fuso (ISO) para conferir o agendamento sem agendar")
    args = parser.parse_args(argv)
    try:
        if args.comando == "login":
            print(AVISO)
            print("Abrindo o navegador do plugin. Entre no LinkedIn nessa janela.")
            resultado = login(tempo=args.tempo)
        elif args.comando == "ensaio":
            if bool(args.texto) == bool(args.rascunho):
                raise ValueError("no ensaio, informe --texto ou --rascunho (so um dos dois)")
            if args.rascunho:
                import fila

                rascunho = fila.carregar_rascunho(args.rascunho)
            else:
                rascunho = {"kind": "text", "text": args.texto}
            print(AVISO)
            print("Ensaio: o texto sera escrito na caixa do LinkedIn e NADA sera publicado.")
            print("Confira na tela e feche a janela quando terminar.")
            quando = datetime.fromisoformat(args.quando) if args.quando else None
            resultado = ensaio(rascunho, tempo=args.tempo, quando=quando)
        elif args.comando == "status":
            resultado = status()
        else:
            resultado = logout()
    except (ErroDoPlugin, ValueError) as erro:
        print(f"Erro: {erro}", file=sys.stderr)
        return 1
    print(json.dumps(resultado, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
