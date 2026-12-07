#!/bin/sh
# Sobe a tela virtual para o Chromium abrir com janela e depois o servidor MCP
set -e
rm -f /tmp/.X99-lock
Xvfb :99 -screen 0 1280x900x24 -nolisten tcp &
exec python main.py
