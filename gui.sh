#!/usr/bin/env bash
# Git Bash 에서 제어판 열기 (어느 폴더에서 불러도 됨)
#   ./gui.sh            제어판 열기
#   ./gui.sh pull       최신으로 받은 뒤 열기
#   /d/prj/hero-pattern-alert/gui.sh   처럼 전체 경로로, 또는 별칭(alias)으로 — README_4단계_슬랙.md 15장
DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)" || exit 1
cd "$DIR" || exit 1
if [ "$1" = "pull" ]; then
  git pull --ff-only || exit 1
fi
cmd //c gui.bat
