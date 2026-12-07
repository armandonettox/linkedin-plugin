#!/bin/sh
# Sessao temporaria para a pessoa entrar no LinkedIn: tela virtual, VNC e noVNC (pagina web).
# Uso: login-novnc.sh [login|ensaio|status|logout ...]. Sem argumento roda o login.
set -e
rm -f /tmp/.X99-lock
Xvfb :99 -screen 0 1280x900x24 -nolisten tcp &
sleep 1
senha=$(python -c "import secrets; print(secrets.token_urlsafe(9))")
x11vnc -storepasswd "$senha" /tmp/vnc.pass >/dev/null 2>&1
x11vnc -display :99 -rfbauth /tmp/vnc.pass -localhost -forever -shared -quiet -rfbport 5900 &
websockify --web /usr/share/novnc 6080 localhost:5900 &
echo "Senha do VNC: $senha"
echo "Abra http://localhost:6080/vnc.html pelo tunel SSH e entre no LinkedIn na janela."
if [ $# -eq 0 ]; then
    set -- login
fi
exec python navegador.py "$@"
