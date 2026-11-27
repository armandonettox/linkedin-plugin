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
from datetime import datetime, timezone

import seguranca
from erros import ErroDePagina, ErroDoPlugin, NavegadorIndisponivel, PublicadorIndisponivel, TipoNaoSuportado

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
TIPOS_NO_NAVEGADOR = ("text", "link")
# Enderecos para onde o LinkedIn manda quem nao esta logado
ENDERECOS_SEM_LOGIN = ("/login", "/authwall", "/checkpoint", "/uas/")
# Rotulos do botao que abre a caixa de post, em portugues e em ingles
BOTAO_DE_POST = re.compile(r"come[cç]ar (um |uma )?(post|publica[cç][aã]o)|start a post", re.I)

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

    def escrever(self, texto: str) -> None:
        """Escreve o texto na caixa e confere que ele apareceu. Nao clica em Publicar."""
        # O editor pode ainda estar se montando logo depois de abrir: tenta de novo (nada e enviado)
        ultimo = None
        for _tentativa in range(TENTATIVAS_DE_ESCRITA):
            try:
                self._esperar("a caixa de texto do post", lambda: self._editor.click(timeout=ESPERA_DA_PAGINA_MS // 3))
                self._esperar("a caixa de texto do post", lambda: self._editor.fill(texto, timeout=ESPERA_DA_PAGINA_MS // 3))
                escrito = self._esperar("o texto na caixa", lambda: self._editor.inner_text())
                if " ".join(texto.split())[:40] in " ".join(escrito.split()):
                    return
                ultimo = ErroDePagina("o texto nao apareceu na caixa do post como esperado. Nada foi publicado.")
            except ErroDePagina as erro:
                ultimo = erro
            self._pagina.wait_for_timeout(1000)
        raise ultimo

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
    """Texto que vai na caixa do site. So texto e link por enquanto; o link vai no fim do texto."""
    tipo = rascunho.get("kind")
    if tipo not in TIPOS_NO_NAVEGADOR:
        raise TipoNaoSuportado(f"o tipo {tipo} ainda nao e publicado pelo navegador nesta versao")
    texto = seguranca.validar_texto(rascunho.get("text", ""))
    if tipo == "link":
        texto = f"{texto}\n\n{rascunho['link']}"
    return texto


def ensaio(rascunho: dict, tempo: int = TEMPO_PADRAO, abrir=None) -> dict:
    """Escreve o post na caixa do LinkedIn e PARA: nunca clica em Publicar.

    A janela fica aberta para a pessoa conferir. Ao fechar a janela, o rascunho do site e descartado.
    """
    exigir_liberacao()
    texto = texto_do_post(rascunho)
    sessao = (abrir or abrir_sessao)()
    try:
        sessao.abrir_feed()
        sessao.abrir_caixa_de_post()
        sessao.escrever(texto)
        sessao.esperar_ate_fechar(tempo)
    finally:
        sessao.fechar()
    return {"ensaio": True, "publicado": False, "caracteres": len(texto)}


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
            resultado = ensaio(rascunho, tempo=args.tempo)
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
