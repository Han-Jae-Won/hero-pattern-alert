// APK 빌드 때 GitHub Actions 가 이 파일을 덮어써서 접속 토큰을 넣는다 (secrets.WEBAPP_TOKEN).
// 저장소에는 토큰을 넣지 않는다. 웹에서는 비어 있는 그대로 쓴다.
window.PB_BUILD_TOKEN = '';
