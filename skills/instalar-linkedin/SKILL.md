---
name: instalar-linkedin
description: Instala e diagnostica o linkedin-plugin: cria o app no LinkedIn Developers, faz o login e confere o modo. Use quando a pessoa pedir para instalar, configurar ou consertar a conexao com o LinkedIn, ou quando as ferramentas linkedin nao aparecerem.
---

# Instalar o linkedin-plugin

## Passos
1. Rode `scripts/verificar_instalacao.py` para ver o que falta (uv, login, modo, pasta de dados).
2. Se nao houver app, guie a pessoa pelo passo a passo do LinkedIn Developers (produto "Share on LinkedIn", escopo `w_member_social`, redirecionamento em `http://127.0.0.1`).
3. Chame `start_login`. O navegador abre e a PESSOA entra no LinkedIn e autoriza; avise que voce vai esperar. Se a ferramenta nao existir, peca para a pessoa rodar `python auth.py login`.
4. Confirme com `auth_status` e `get_account` que a conta e o modo estao certos.
5. Explique os tres modos e mantenha `draft` ate a pessoa escolher outro.

## Regras
- Nunca leia nem mostre o conteudo de `token.json` ou `client_secret.json`.
- Nunca mude `LINKEDIN_MODE` por conta propria.
- O backend de navegador so e explicado se a pessoa perguntar, sempre com o aviso de risco para a conta.

## Motivacao
O login autoriza publicar na conta da pessoa. O agente pode iniciar o fluxo, mas a senha e a autorizacao ficam com a pessoa, no navegador; assim a autorizacao continua sendo dela e o agente nunca toca na senha. Manter `draft` como ponto de partida evita que uma instalacao recem-feita publique algo sem querer.
