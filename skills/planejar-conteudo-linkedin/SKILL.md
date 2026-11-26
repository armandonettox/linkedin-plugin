---
name: planejar-conteudo-linkedin
description: Monta um calendario de posts de LinkedIn e coloca na fila local com datas. Use quando a pessoa pedir para planejar a semana ou o mes de conteudo, ou para agendar varios posts.
---

# Planejar conteudo no LinkedIn

## Passos
1. Pergunte o tema central e a frequencia (uma pergunta por vez).
2. Proponha uma lista de posts com tipo, tema e data, sem criar nada ainda.
3. Depois da aprovacao, crie um rascunho por post com `create_draft`.
4. Agende cada um com `schedule_post`, em horarios diferentes e espacados.
5. Mostre a fila com `list_queue` e lembre que o `run-due` precisa estar ligado para publicar.

## Regras
- Nunca agende sem a pessoa aprovar a lista.
- No maximo um post por dia, salvo pedido explicito.
- Varie o tipo de post ao longo da semana.

## Motivacao
Agendar muitos posts de uma vez e dificil de desfazer se a pessoa nao viu o conjunto. Mostrar a lista antes e espacar as datas evita spam e da chance de ajustar o plano.
