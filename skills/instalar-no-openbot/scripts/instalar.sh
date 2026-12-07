#!/bin/sh
# Instala o servidor do linkedin-plugin no ambiente de quem roda o script, sem root.
# Pode rodar de novo sem problema. Nao faz login e nao muda o modo de publicacao.
set -eu

raiz=$(cd "$(dirname "$0")/../../.." && pwd)
export PATH="$HOME/.local/bin:$PATH"

if ! command -v uv >/dev/null 2>&1; then
    if ! command -v curl >/dev/null 2>&1; then
        echo "erro: nao ha uv nem curl neste ambiente; instale o uv (https://docs.astral.sh/uv/) e rode de novo" >&2
        exit 1
    fi
    echo "uv nao encontrado: instalando o uv na pasta do usuario (instalador oficial, sem root)"
    curl -LsSf https://astral.sh/uv/install.sh | sh
fi
uv --version

cd "$raiz/server"
echo "instalando as dependencias do servidor"
uv sync --frozen --no-dev --extra browser

echo "baixando o Chromium do Playwright"
.venv/bin/playwright install chromium

# Confere que o servidor e o Playwright carregam
uv run --frozen --no-dev --extra browser python -c "import mcp, playwright; print('instalacao conferida')"
echo "pronto. Proximo passo: cadastrar o servidor MCP (stdio) com o comando: sh $raiz/skills/instalar-no-openbot/scripts/iniciar-servidor.sh"
