#!/bin/zsh
# Starts Claude Code on devmac inside tmux session "pop", in the Terminal app context
# (so macOS privacy permissions granted to Terminal apply: screenshots, clicks).
# Attach from another machine: ssh -t devmac /opt/homebrew/bin/tmux attach -t pop
export PATH=/opt/homebrew/bin:$HOME/.local/bin:$PATH
cd ~/Documents/projects/pop-unreal || exit 1
if ! tmux has-session -t pop 2>/dev/null; then
  tmux new-session -d -s pop -x 220 -y 50 \
    "claude --dangerously-skip-permissions 'Прочитай docs/devmac-setup.md и выполни все шаги по порядку. Отчёт по-русски.'"
fi
exec tmux attach -t pop
