#!/usr/bin/env bash
# Git Bash 에서 제어판 열기:  ./gui.sh        (먼저 최신으로 받으려면: ./gui.sh pull)
cd "$(dirname "$0")" || exit 1
if [ "$1" = "pull" ]; then
  git pull --ff-only || exit 1
fi
cmd //c gui.bat
