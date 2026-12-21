# APK test (free emulator)
Installs, launches and screenshots 8 WebView-shell APKs on a free GitHub Actions Android emulator (API 34).
APKs are stored base64-encoded (apks-b64/) and decoded by the workflow before testing. No secrets; shells load public URLs only.
