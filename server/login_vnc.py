"""Login no LinkedIn por noVNC, para servidor sem tela (container).

O agente chama start_login e recebe na hora o endereco e uma senha temporaria do VNC; a PESSOA abre o
endereco (por tunel SSH), entra no LinkedIn na janela do navegador e o VNC se desliga sozinho. So liga quando
a variavel LINKEDIN_LOGIN_VNC esta ligada e o backend e o de navegador. A senha do LinkedIn nunca passa pelo
agente nem por este codigo.
"""

import os
import secrets
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

import navegador
from erros import NavegadorIndisponivel

PORTA_PADRAO = 6080
PORTA_VNC = 5900
PASTA_NOVNC = "/usr/share/novnc"
ESPERA_DO_PROCESSO = 5

_trava = threading.Lock()
_sessao = None


class _Sessao:
    """Uma sessao de login: os processos do VNC, a pasta da senha e o resultado."""

    def __init__(self, info: dict, processos: list, pasta_senha: Path):
        self.info = info
        self.processos = processos
        self.pasta_senha = pasta_senha
        self.thread = None
        # None enquanto roda; depois "concluido" ou o texto do erro
        self.resultado = None


def habilitado(ambiente=None) -> bool:
    ambiente = os.environ if ambiente is None else ambiente
    return ambiente.get("LINKEDIN_LOGIN_VNC", "").strip() == "1"


def porta(ambiente=None) -> int:
    ambiente = os.environ if ambiente is None else ambiente
    texto = ambiente.get("LINKEDIN_LOGIN_VNC_PORT", "").strip() or str(PORTA_PADRAO)
    if not texto.isdigit() or not 1024 <= int(texto) <= 65535:
        raise ValueError("a porta do login por noVNC deve ser um numero entre 1024 e 65535")
    return int(texto)


def estado() -> dict:
    """Andamento do login por VNC para o auth_status. Vazio quando nunca houve sessao. Nunca traz a senha."""
    sessao = _sessao
    if sessao is None:
        return {}
    if sessao.resultado is None:
        return {"login_em_andamento": True}
    return {"login_em_andamento": False, "login_resultado": sessao.resultado}


def _resposta(sessao: _Sessao) -> dict:
    return dict(sessao.info)


def _encerrar(sessao: _Sessao) -> None:
    """Desliga o VNC e apaga o arquivo da senha, mesmo que um dos passos falhe."""
    for processo in sessao.processos:
        try:
            processo.terminate()
            processo.wait(timeout=ESPERA_DO_PROCESSO)
        except Exception:
            try:
                processo.kill()
            except Exception:
                pass
    shutil.rmtree(sessao.pasta_senha, ignore_errors=True)


def _rodar(sessao: _Sessao, tempo: int, fazer_login) -> None:
    resultado = "concluido"
    try:
        fazer_login(tempo=tempo)
    except Exception as erro:
        resultado = f"erro: {erro}"
    finally:
        _encerrar(sessao)
        sessao.resultado = resultado


def iniciar(tempo: int, *, ambiente=None, procurar=shutil.which, lancar=subprocess.Popen,
            executar=subprocess.run, fazer_login=None, pasta_novnc=PASTA_NOVNC) -> dict:
    """Liga o VNC e abre o login em segundo plano. Responde na hora com o endereco e a senha do VNC."""
    global _sessao
    navegador.exigir_liberacao()
    ambiente = os.environ if ambiente is None else ambiente
    with _trava:
        if _sessao is not None and _sessao.resultado is None:
            return _resposta(_sessao)
        x11vnc, websockify = procurar("x11vnc"), procurar("websockify")
        if not (x11vnc and websockify and Path(pasta_novnc).is_dir()):
            raise NavegadorIndisponivel(
                "o login por noVNC precisa de x11vnc, websockify e noVNC no servidor (a imagem do container ja traz)"
            )
        tela = ambiente.get("DISPLAY", "").strip()
        if not tela:
            raise NavegadorIndisponivel("o login por noVNC precisa de uma tela virtual (DISPLAY) no servidor")
        porta_web = porta(ambiente)
        senha = secrets.token_urlsafe(9)
        pasta = Path(tempfile.mkdtemp(prefix="linkedin-vnc-"))
        processos = []
        try:
            arquivo = pasta / "vnc.pass"
            executar([x11vnc, "-storepasswd", senha, str(arquivo)], check=True, capture_output=True)
            saida = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
            # O VNC escuta so dentro do container; quem expoe a porta web e o proprio container
            processos.append(lancar([x11vnc, "-display", tela, "-rfbauth", str(arquivo), "-localhost",
                                     "-forever", "-shared", "-quiet", "-rfbport", str(PORTA_VNC)], **saida))
            processos.append(lancar([websockify, "--web", pasta_novnc, str(porta_web),
                                     f"localhost:{PORTA_VNC}"], **saida))
        except Exception as erro:
            _encerrar(_Sessao({}, processos, pasta))
            raise NavegadorIndisponivel("nao foi possivel ligar o VNC do login") from erro
        info = {
            "login_em_andamento": True,
            "endereco": f"http://localhost:{porta_web}/vnc.html",
            "senha_vnc": senha,
            "expira_em_segundos": tempo,
            "instrucao": (
                f"Peca a pessoa para abrir o endereco (por tunel SSH ate a porta {porta_web} do servidor), digitar "
                "a senha do VNC e entrar no LinkedIn na janela que aparece. Voce nunca ve a senha do LinkedIn. "
                "Depois confirme com auth_status."
            ),
        }
        sessao = _Sessao(info, processos, pasta)
        sessao.thread = threading.Thread(
            target=_rodar, args=(sessao, tempo, fazer_login or navegador.login), daemon=True
        )
        _sessao = sessao
        sessao.thread.start()
        return _resposta(sessao)
