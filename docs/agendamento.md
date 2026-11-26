# Agendamento e o comando run-due

O LinkedIn nao agenda posts por API, entao o plugin guarda a fila no seu computador (`~/.linkedin-plugin/queue`). Nada publica sozinho: algo precisa rodar o comando abaixo de tempos em tempos.

```bash
python server/fila.py run-due
```

## O que o run-due faz em cada modo

| Modo | O que acontece com um post que venceu |
|---|---|
| `draft` | Nada e publicado. O post fica na fila e aparece em `bloqueados` no relatorio. |
| `two-step` | Vira um pedido de confirmacao. Voce publica com `confirm.py publish <pedido>`. Pedidos ja aprovados sao publicados no proximo run-due. |
| `direct` | E publicado na hora. |

Em caso de erro, o post tem 3 tentativas. Depois disso vai para `failed/` e para de tentar. O relatorio mostra o erro de cada post, sem parar os outros.

O run-due usa um arquivo de trava: duas execucoes ao mesmo tempo nao publicam o mesmo post duas vezes. Uma trava com mais de 10 minutos e considerada esquecida e ignorada.

## Agendar a execucao

Rode o comando a cada 5 ou 10 minutos.

- **Windows (Agendador de Tarefas):** crie uma tarefa que roda `python <caminho>\server\fila.py run-due` a cada 5 minutos. Defina `LINKEDIN_MODE` no ambiente da tarefa.
- **Linux e macOS (cron):** `*/5 * * * * LINKEDIN_MODE=direct python /caminho/server/fila.py run-due`
- **Agentes autonomos (OpenBot, GrokBot):** chame o comando no ciclo do proprio agente.

## Datas

`schedule_post` aceita datas ISO 8601 **com fuso**, por exemplo `2026-12-01T09:00:00-03:00` ou `2026-12-01T12:00:00Z`. Datas sem fuso ou no passado sao recusadas.
