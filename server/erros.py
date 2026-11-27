"""Erros do plugin, num lugar so, para a fila, a API e o servidor usarem os mesmos."""


class ErroDoPlugin(Exception):
    """Base dos erros que viram uma resposta de ferramenta (nunca contem token nem segredo)."""


class ErroDeApi(ErroDoPlugin):
    """O LinkedIn recusou o pedido ou nao foi possivel falar com ele; vale tentar de novo depois."""


class PublicacaoIncerta(ErroDoPlugin):
    """O pedido foi enviado, mas a resposta se perdeu: o post pode ter sido publicado."""


class PublicadorIndisponivel(ErroDoPlugin):
    """Nao da para publicar agora (sem login, login vencido ou modulo ausente)."""


class ErroDePagina(ErroDoPlugin):
    """A pagina do LinkedIn nao tem o que o plugin espera (mudou ou nao carregou); nada foi enviado."""


class NavegadorIndisponivel(PublicadorIndisponivel):
    """O backend de navegador nao pode rodar (nao liberado, sem Playwright ou sem navegador)."""


class TipoNaoSuportado(ErroDoPlugin):
    """O tipo de post ainda nao e publicado pela API nesta versao."""
