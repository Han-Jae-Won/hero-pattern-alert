# Windows 글자 인식(OCR) 언어팩: 영어(숫자·종목코드) + 한국어. 관리자 권한 필요.
$ErrorActionPreference = "Continue"
$caps = Get-WindowsCapability -Online | Where-Object { $_.Name -like "Language.OCR*en-US*" -or $_.Name -like "Language.OCR*ko-KR*" }
foreach ($c in $caps) {
    if ($c.State -ne "Installed") {
        Write-Host ("installing: " + $c.Name)
        Add-WindowsCapability -Online -Name $c.Name | Out-Null
    } else {
        Write-Host ("already installed: " + $c.Name)
    }
}
