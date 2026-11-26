# Publicacao pela API

Nesta versao a API publica posts de **texto** e de **link**. Imagem, carrossel em PDF, enquete e video podem ser guardados como rascunho e agendados, mas ainda nao sao publicados: o `run-due` deixa esses posts na fila, sem gastar tentativas, e avisa no relatorio.

## Como o post e enviado

Um unico `POST /rest/posts` por publicacao, com o autor da sua conta (`urn:li:person:...`), visibilidade publica e distribuicao no feed principal. Os cabecalhos `LinkedIn-Version` (variavel `LINKEDIN_API_VERSION`, padrao `202606`) e `X-Restli-Protocol-Version: 2.0.0` vao em toda chamada.

- **Texto:** o campo `commentary` recebe o seu texto. Caracteres que o LinkedIn le como formatacao (`( ) [ ] { } < > | @ # * _ ~` e a barra invertida) ganham uma barra na frente, para o post nao ser cortado. `#palavra` vira hashtag de verdade. Mencoes (`@pessoa`) nao sao suportadas: o `@` aparece como texto.
- **Link:** vai como cartao de artigo, com o titulo que voce informar em `link_title`, ou o dominio do endereco. O plugin nao busca imagem de previa do link.

## Erros e tentativas

| Situacao | O que acontece |
|---|---|
| Sem login ou login vencido | Nada e enviado. O `run-due` para, sem gastar tentativas, e diz para chamar `start_login`. |
| 401, 403, 429, 5xx | Erro com mensagem clara. O post tem 3 tentativas e depois vai para `failed/`. |
| Recusa do post (400, 422...) | Erro com a mensagem do LinkedIn. Mesmas 3 tentativas. |
| Sem resposta depois do envio (tempo esgotado, conexao cortada) | **Resultado incerto:** o post pode ter sido publicado. Vai direto para `failed/`, sem nova tentativa automatica. Confira no LinkedIn antes de tentar de novo. |

Nao ha repeticao automatica dentro do envio: repetir um POST que talvez tenha funcionado criaria um post duplicado.

O token nunca aparece em mensagens de erro, relatorios nem logs.

## Ainda nao confirmado com a API real

Estes pontos foram feitos a partir da documentacao do LinkedIn e so o primeiro teste com a sua conta vai confirmar:

- o formato das hashtags (`{hashtag|\#|palavra}`) e a lista de caracteres escapados;
- se o cartao de link sem imagem de previa e aceito do jeito que esta;
- se a versao `202606` da API esta ativa (ajuste `LINKEDIN_API_VERSION` se o LinkedIn recusar).
