#!/bin/sh
# Inicia o servidor MCP do linkedin-plugin por stdio, com o backend de navegador ligado.
# Com o argumento "navegador", roda no mesmo ambiente o comando de login e ensaio:
#   iniciar-servidor.sh navegador login | status | ensaio --texto "..."
# Se o ambiente nao tem tela (DISPLAY vazio), sobe uma tela virtual propria: ela e invisivel
# para a pessoa, entao o login no LinkedIn so funciona quando DISPLAY aponta para uma tela que ela ve.
# Variaveis LINKEDIN_* ja definidas no ambiente valem mais que os padroes daqui.
# O modo de publicacao nao e definido aqui: sem LINKEDIN_MODE o servidor so cria rascunhos.
set -eu

raiz=$(cd "$(dirname "$0")/../../../server" && pwd)
export PATH="$HOME/.local/bin:$PATH"
export LINKEDIN_BACKEND="${LINKEDIN_BACKEND:-browser}"
export LINKEDIN_ALLOW_BROWSER="${LINKEDIN_ALLOW_BROWSER:-1}"
export LINKEDIN_BROWSER_CHANNEL="${LINKEDIN_BROWSER_CHANNEL:-chromium}"

alvo=main.py
if [ "${1:-}" = "navegador" ]; then
    alvo=navegador.py
    shift
fi

if [ -z "${DISPLAY:-}" ]; then
    echo "linkedin-plugin: sem DISPLAY, usando uma tela virtual invisivel (o login nao sera possivel nela)" >&2
    # O xvfb-run junta o stderr do comando no stdout, e no stdio o stdout e so do protocolo MCP:
    # guarda o stderr original no descritor 3 e devolve o stderr do servidor para ele
    exec 3>&2
    exec xvfb-run -a sh -c 'exec "$@" 2>&3' sh uv --directory "$raiz" run --frozen --no-dev --extra browser "$alvo" "$@"
fi
exec uv --directory "$raiz" run --frozen --no-dev --extra browser "$alvo" "$@"
