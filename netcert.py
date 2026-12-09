"""인터넷 조회(KRX·네이버 등)가 Windows 인증서 저장소를 쓰게 한다.

백신·보안 프로그램이 HTTPS 를 검사하면 그 프로그램의 루트 인증서가 Windows 저장소에만 있어서
Python(requests·urllib)이 'CERTIFICATE_VERIFY_FAILED ... self-signed certificate in certificate chain'
으로 실패한다. 검증을 끄지 않고 truststore 로 Windows(=브라우저와 같은) 인증서 저장소를 쓴다.
truststore 가 없으면 한 번 자동 설치를 시도한다 (install.bat 에도 들어 있음).
"""
from __future__ import annotations

import subprocess
import sys

_DONE = False


def use_system_certs() -> bool:
    """한 번만 실행. 성공하면 True (이후 이 프로세스의 ssl·requests·urllib 이 시스템 인증서 저장소 사용)."""
    global _DONE
    if _DONE:
        return True
    try:
        import truststore
    except ImportError:
        try:
            subprocess.run([sys.executable, "-m", "pip", "install", "-q", "truststore"], timeout=180,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            import truststore
        except Exception:
            return False
    try:
        truststore.inject_into_ssl()
        _DONE = True
    except Exception:
        return False
    return True


def is_cert_error(e: BaseException) -> bool:
    return "CERTIFICATE_VERIFY_FAILED" in str(e) or "certificate verify failed" in str(e)


CERT_HINT = ("인증서 확인 실패: 백신·보안 프로그램의 HTTPS 검사 때문일 수 있습니다. "
             "install.bat 을 다시 실행해 truststore 를 설치한 뒤 다시 해 보세요")
