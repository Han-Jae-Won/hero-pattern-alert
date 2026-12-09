"""bat 파일용 한글 안내문 (bat 안에 한글을 쓰면 chcp 65001 에서 줄이 깨져 명령으로 실행되는 문제가 있어 여기 둠).

  python msg.py 키
"""
import sys

MSG = {
    "autostart_ok": "등록 완료. 다음 Windows 로그인부터 자동 시작, 평일 08:30 마다 영웅문 접속 점검.",
    "admin_fail": "등록 실패: 이 파일을 마우스 오른쪽 버튼 - 관리자 권한으로 실행 하세요.",
    "bot_ok": "등록 완료. 다음 Windows 로그인부터 명령봇이 자동 시작됩니다. 끄기: schtasks /Delete /TN HeroPatternBot /F",
    "need_admin": "[관리자 권한이 필요합니다] 이 파일을 마우스 오른쪽 버튼 - '관리자 권한으로 실행' 으로 다시 실행하세요.",
    "vm_done": "완료: 절전·화면 끄기·화면 보호기·잠금 화면 끔.\nWindows 자동 로그인은 README 13장의 Autologon 안내를 따르세요.",
    "ocr_pip": "[현재가 읽기용 Windows 글자 인식 설치 - 실패해도 알림은 동작합니다]",
    "ocr_pack": "[글자 인식 언어팩(영어·한국어) - 관리자 권한으로 실행했을 때만 설치]",
    "ocr_skip": " 관리자 권한이 아니라 건너뜁니다. 나중에 ocr_setup.bat 을 관리자 권한으로 실행하세요.",
    "ocr_start": "글자 인식 언어팩을 확인/설치합니다. 인터넷 연결이 필요하고 몇 분 걸릴 수 있습니다...",
    "ocr_done": "끝났습니다. sim.bat / alert.bat 을 다시 실행하세요.",
    "fulltest_ok": "등록 완료. 이제 full_test_run.bat 을 더블클릭하면 관리자 확인 창 없이 전체 시험이 새 창에서 시작됩니다.",
    "fulltest_missing": "예약 작업이 없습니다. full_test_setup.bat 을 마우스 오른쪽 버튼 - 관리자 권한으로 한 번 실행하세요.",
    "remote_ok": "완료: 방화벽 포트를 열고, 다음 Windows 로그인부터 원격 에이전트가 자동 시작됩니다.\n"
                 "지금 바로 켜려면 remote_agent.bat 실행. 끄기: schtasks /Delete /TN HeroPatternRemote /F",
    "import_ask": "스크린샷 폴더를 이 파일 위에 끌어다 놓거나, 아래에 폴더 경로를 붙여넣으세요.",
}

if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print(MSG.get(sys.argv[1] if len(sys.argv) > 1 else "", ""))
