#!/usr/bin/env bash
# Git Bash 에서 알림 바로 시작 (= 제어판 F5: 영웅문 자동 로그인 → 알림). 어느 폴더에서 불러도 됨.
#   ./alert_start.sh        제어판을 열고(이미 열려 있으면 그 제어판이) 바로 알림 시작
#   ./alert_start.sh pull   최신으로 받은 뒤 시작
DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)" || exit 1
cd "$DIR" || exit 1
if [ "$1" = "pull" ]; then
  git pull --ff-only || exit 1
fi
cmd //c gui.bat start
echo "알림 시작 요청을 보냈습니다. 제어판의 작은 진행 창에서 확인하세요."
