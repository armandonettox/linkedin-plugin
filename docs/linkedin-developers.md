# Criar o app no LinkedIn Developers

1. Entre em https://www.linkedin.com/developers/apps e crie um app. O LinkedIn pede uma Pagina de empresa para associar ao app.
2. Na aba Products, solicite "Share on LinkedIn" e "Sign In with LinkedIn using OpenID Connect".
3. Na aba Auth, adicione `http://127.0.0.1:8765/callback` como URL de redirecionamento (se mudar a porta em `LINKEDIN_REDIRECT_PORT`, mude aqui tambem).
4. Copie o Client ID e o Client Secret e guarde em `LINKEDIN_CLIENT_ID` e `LINKEDIN_CLIENT_SECRET`, ou num arquivo `client.json` com `client_id` e `client_secret` na pasta de dados (`~/.linkedin-plugin`). Nunca no repositorio.
5. Peca ao agente para chamar `start_login`, ou rode `python server/auth.py login`. O navegador abre, voce entra no LinkedIn e autoriza o escopo `w_member_social`.

Os tokens do LinkedIn expiram. Quando isso acontecer, rode o login de novo.

Nunca coloque o Client Secret nem o token em arquivos do repositorio.
