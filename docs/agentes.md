# Usar com cada agente

O servidor e um comando MCP por stdio: `uv --directory <caminho>/server run main.py`. Defina `LINKEDIN_MODE` no ambiente do servidor para escolher o modo.

Os formatos de cadastro abaixo ainda nao foram confirmados em cada agente e podem mudar.

## Claude Code
Plugin: o `.mcp.json` e o `hooks/hooks.json` do repositorio sao lidos sozinhos. Os comandos aparecem como `/linkedin:*`.

## Codex
Cadastre o servidor na configuracao de MCP do Codex, com o comando acima e a variavel `LINKEDIN_MODE`.

## OpenBot e GrokBot
Agentes autonomos: aqui faz sentido `LINKEDIN_MODE=direct`. Ligue o `run-due` no ciclo do agente para publicar a fila.

Instalacao dentro do proprio OpenBot: a skill `skills/instalar-no-openbot/SKILL.md` instala tudo no ambiente do agente (sem root) e cadastra o servidor por stdio; o prompt que dispara a skill esta no README. Ela deixa o modo em `draft`.

Login sem terminal: o agente chama `start_login`, o navegador abre, voce entra no LinkedIn e autoriza. O agente nao ve a senha nem o token. Se o agente tem navegador proprio, ele pode abrir a pagina, mas quem digita a senha e autoriza e voce.

## Antigravity e outros
Qualquer agente com suporte a MCP por stdio serve. Use o mesmo comando e as mesmas variaveis.

## Regra comum
Em qualquer agente, so o modo `direct` permite que o agente publique sem voce. Escolha o modo conscientemente.
