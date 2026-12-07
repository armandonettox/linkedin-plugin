# linkedin-plugin

LinkedIn para agentes de IA: um servidor MCP seguro por padrao (so rascunhos), com publicacao em duas etapas ou direta, fila de agendamento local e skills para escrever posts. Funciona com qualquer agente que fale MCP e tambem vem como plugin do Claude Code.

English: [README.md](README.md).

> Status: posts de texto e de link sao publicados pela API; imagem, carrossel em PDF, enquete e video sao guardados como rascunho e entram na fila, mas ainda nao sao publicados. Ainda nao testado com uma conta real do LinkedIn. Veja [docs/publicacao.md](docs/publicacao.md).

## O que faz

- Cria posts de texto, imagem, link, documento (carrossel em PDF), enquete e video.
- Guarda rascunhos localmente e agenda posts numa fila local (`run-due` publica o que venceu).
- Publica no modo que voce escolher: `draft`, `two-step` ou `direct`.
- Usa a API oficial do LinkedIn por padrao. Existe um backend por navegador, mas e opcional e desligado.

## Modos

| Modo | O que o agente pode fazer |
|---|---|
| `draft` (padrao) | Criar e guardar rascunhos. Nada chega ao LinkedIn. |
| `two-step` | Preparar um pedido. Voce publica rodando `confirm.py` no terminal e digitando `publicar`. |
| `direct` | Publicar sozinho. Pensado para agentes autonomos. Precisa ser escolhido de forma explicita. |

As ferramentas de publicar nao existem em um modo que nao as permite.

## Backend por navegador (opcional, desligado)

`LINKEDIN_BACKEND=browser` so funciona junto com `LINKEDIN_ALLOW_BROWSER=1`. Automatizar o site do LinkedIn pode violar os termos dele e levar a restricao da sua conta. A API oficial e o caminho seguro.

Como funciona: o plugin abre um perfil proprio do Chrome (separado do seu) e voce entra no LinkedIn nessa janela. O plugin nunca le sua senha nem seus cookies. Instale o extra com `uv sync --project server --extra browser` e rode `python server/navegador.py login`.

- **Ensaio:** `python server/navegador.py ensaio --texto "..."` digita o post na caixa do LinkedIn e confere que o post e publico e que o botao Publicar esta pronto, mas nunca clica em Publicar.
- **Publicacao:** posts de texto, de link e de imagem. O plugin clica em Publicar uma vez, depois de conferir a pagina, o texto exato, a imagem anexada, a visibilidade publica e um unico botao Publicar habilitado. Se algo ficar incerto depois do clique, o post vai para `failed/` e nunca e repetido sozinho; confira no LinkedIn antes de tentar de novo.
- **Agendar no LinkedIn:** `python server/fila.py agendar-linkedin <id do rascunho> --sim` entrega ao agendador do proprio LinkedIn (o relogio ao lado de Publicar) um post que ja esta na fila local, com a data e a hora da fila. O LinkedIn passa a guardar o agendamento e publica no horario mesmo com o seu computador desligado; voce ve e cancela no LinkedIn, na janela do relogio, em "Agendamento realizado (N)". O plugin digita a data e a hora e so segue quando a linha de resumo do proprio LinkedIn mostra exatamente essa data e hora. O post sai da fila local para nao ser publicado duas vezes. O fuso e o do seu computador.
- PDF, enquete e video ainda nao sao publicados pelo backend por navegador.

## Instalar

```bash
git clone https://github.com/armandonettox/linkedin-plugin
cd linkedin-plugin
uv sync --project server
```

Crie um app no LinkedIn Developers (produto "Share on LinkedIn", escopo `w_member_social`, URL de redirecionamento `http://127.0.0.1:8765/callback`) e faca o login pelo navegador. Peca ao agente para chamar `start_login`, ou rode:

```bash
python server/auth.py login
```

Uma aba do navegador abre, voce entra no LinkedIn e autoriza, e o token fica guardado so no seu computador. O agente nunca ve a sua senha nem o token.

No modo `two-step`, `confirm.py publish <id>` pede a palavra `publicar` no terminal, ou numa pagina local (`127.0.0.1`) quando nao ha terminal. Um agente com navegador proprio poderia clicar nessa pagina; para esses agentes use `direct`.

Registre o servidor no seu agente com `uv --directory <caminho>/server run main.py`. Veja [docs/agentes.md](docs/agentes.md).

## Instalar no OpenBot

O OpenBot consegue instalar o plugin sozinho. Mande este prompt para ele:

```text
Instale o servidor MCP linkedin-plugin no seu proprio ambiente.
1. Clone https://github.com/armandonettox/linkedin-plugin em ~/linkedin-plugin. Se a pasta ja existir, rode git pull --ff-only nela.
2. Leia skills/instalar-no-openbot/SKILL.md nessa pasta e siga passo a passo.
3. Mantenha o modo de publicacao em draft. Nao publique nem agende nada.
4. Nunca peca a minha senha do LinkedIn: eu mesmo entro na janela do navegador. Avise sempre que eu precisar fazer algo.
```

A skill instala o `uv`, as dependencias e o Chromium nas pastas do proprio agente (sem root), cadastra o servidor por stdio e espera voce entrar no LinkedIn. A janela do login abre na tela do agente no OpenBot, entao voce precisa de um jeito de ver essa tela; sem tela visivel a skill para e avisa. Ela usa o backend de navegador, com o risco descrito acima.

## Agendamento

O LinkedIn nao tem API de agendamento, entao o plugin guarda uma fila local. Rode `python server/fila.py run-due` a cada poucos minutos (Agendador de Tarefas, cron ou o ciclo do seu agente): no modo `draft` nada e publicado, no `two-step` os posts vencidos viram pedidos de confirmacao, no `direct` sao publicados. Detalhes em [docs/agendamento.md](docs/agendamento.md).

## Variaveis de ambiente

| Variavel | Padrao | Para que serve |
|---|---|---|
| `LINKEDIN_MODE` | `draft` | `draft`, `two-step` ou `direct` |
| `LINKEDIN_BACKEND` | `api` | `api` ou `browser` |
| `LINKEDIN_ALLOW_BROWSER` | vazio | Precisa ser `1` para liberar o backend por navegador |
| `LINKEDIN_WEB_BASE_URL` | site do LinkedIn | Aponta o backend por navegador para um site de mentira nos testes |
| `LINKEDIN_BROWSER_CHANNEL` | `chrome` | Navegador do backend por navegador: `chrome`, `msedge` ou `chromium` (o que o Playwright baixa) |
| `LINKEDIN_API_BASE_URL` | API do LinkedIn | Aponta o servidor para um LinkedIn de mentira nos testes |
| `LINKEDIN_DATA_DIR` | `~/.linkedin-plugin` | Onde ficam rascunhos, fila e token |
| `LINKEDIN_API_VERSION` | `202606` | Versao da API do LinkedIn no cabecalho (`AAAAMM`) |
| `LINKEDIN_MEDIA_DIR` | `~/.linkedin-plugin/media` | Unica pasta de onde imagens, PDFs e videos sao aceitos |
| `LINKEDIN_CLIENT_ID` | vazio | Client ID do seu app do LinkedIn (ou `client.json` na pasta de dados) |
| `LINKEDIN_CLIENT_SECRET` | vazio | Client secret do seu app do LinkedIn (ou `client.json` na pasta de dados) |
| `LINKEDIN_AUTH_BASE_URL` | site de login do LinkedIn | Aponta o login para um LinkedIn de mentira nos testes |
| `LINKEDIN_REDIRECT_PORT` | `8765` | Porta local do retorno do login; precisa bater com a URL de redirecionamento do app |
| `LINKEDIN_TRANSPORT` | `stdio` | `stdio` ou `streamable-http` (MCP por HTTP, para um agente em outro container) |
| `LINKEDIN_HTTP_HOST` | `127.0.0.1` | Endereco em que o transporte HTTP escuta; fora do 127.0.0.1 exige `LINKEDIN_HTTP_ALLOWED_HOSTS` |
| `LINKEDIN_HTTP_PORT` | `8780` | Porta do transporte HTTP |
| `LINKEDIN_LOGIN_VNC` | vazio | Valor `1` num servidor sem tela (a imagem do container): `start_login` responde na hora com um endereco noVNC e uma senha temporaria de VNC, e voce entra por um tunel SSH |
| `LINKEDIN_LOGIN_VNC_PORT` | `6080` | Porta da pagina noVNC dentro do container |
| `LINKEDIN_HTTP_ALLOWED_HOSTS` | vazio | Nomes de Host (com porta) aceitos pelo transporte HTTP, separados por virgula; nao ha login, entao deixe a porta numa rede privada |

## Testes

```bash
uv run --project server --frozen python -m unittest discover -s tests -v
```

## Licenca

MIT
