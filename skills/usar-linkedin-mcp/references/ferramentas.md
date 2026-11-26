# Ferramentas do servidor e limites

| Ferramenta | Modos | O que faz |
|---|---|---|
| `get_account` | todos | Conta, modo, backend e ferramentas disponiveis |
| `start_login` | todos | Abre o navegador para a pessoa entrar no LinkedIn e autorizar; espera concluir |
| `auth_status` | todos | Diz se ha login e de quem; nunca devolve o token |
| `create_draft` | todos | Cria rascunho (`kind`: text, image, link, document, poll, video) |
| `list_drafts` | todos | Lista rascunhos locais |
| `delete_draft` | todos | Apaga um rascunho local |
| `schedule_post` | todos | Poe um rascunho na fila com data ISO 8601 |
| `list_queue` | todos | Lista a fila |
| `cancel_scheduled` | todos | Tira da fila |
| `request_publish` | two-step | Guarda um pedido; quem publica e `confirm.py` |
| `check_pending_publish` | two-step | Mostra pedidos pendentes |
| `publish_post` | direct | Publica agora |

## Tipos publicados pela API
Nesta versao: `text` e `link` (com `link_title` opcional). `image`, `document`, `poll` e `video` ficam como rascunho ou na fila, sem publicar.

## Resultado incerto
Se a publicacao responder "resultado incerto", o post pode ter sido publicado. Nao tente de novo: peca para a pessoa conferir no LinkedIn.

## Limites
- Texto: ate 3000 caracteres, nao vazio.
- Link: so `https`.
- Midia: so de pastas permitidas, sem `..` no caminho.
- Enquete: pergunta e de duas a quatro opcoes.
