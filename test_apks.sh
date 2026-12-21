#!/usr/bin/env bash
# Install + launch + screenshot every APK in apks/ on a booted emulator/device.
# WORKED = installs, launcher activity starts, process stays alive 12s (WebView load wait), no FATAL EXCEPTION for package.
set -u
mkdir -p results/screenshots results/logcat
SUMMARY=results/SUMMARY.md
echo "# Fresh emulator run (UTC): $(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$SUMMARY"
md5sum apks/*.apk >> "$SUMMARY" 2>/dev/null || true
echo "| APK | Package | Install | Launch | Alive 12s | Crash | Verdict |" >> "$SUMMARY"
echo "|---|---|---|---|---|---|---|" >> "$SUMMARY"
fail=0
for apk in apks/*.apk; do
  name=$(basename "$apk" .apk)
  # aapt2/aapt from SDK build-tools if present, else apkanalyzer, else unknown
  pkg=""
  for tool in aapt2 aapt apkanalyzer; do
    if command -v "$tool" >/dev/null 2>&1; then
      if [ "$tool" = apkanalyzer ]; then pkg=$("$tool" manifest application-id "$apk" 2>/dev/null | tr -d '\r'); 
      else pkg=$("$tool" dump badging "$apk" 2>/dev/null | sed -n "s/^package: name='\([^']*\)'.*/\1/p" | head -1); fi
      [ -n "$pkg" ] && break
    fi
  done
  adb logcat -c >/dev/null 2>&1 || true
  if adb install -r -g "$apk" > "results/${name}-install.txt" 2>&1 && grep -q Success "results/${name}-install.txt"; then inst=OK; else inst=FAIL; fi
  launch=FAIL; alive=NO; crash="?"
  if [ "$inst" = OK ] && [ -n "$pkg" ]; then
    adb shell monkey -p "$pkg" -c android.intent.category.LAUNCHER 1 > "results/${name}-launch.txt" 2>&1 || true
    grep -qi "Events injected: 1" "results/${name}-launch.txt" && launch=OK
    sleep 12
    pid=$(adb shell pidof "$pkg" 2>/dev/null | tr -d '\r')
    [ -n "$pid" ] && alive=YES
    adb exec-out screencap -p > "results/screenshots/${name}.png" 2>/dev/null || true
    adb logcat -d > "results/logcat/${name}.txt" 2>&1 || true
    if grep -A5 "FATAL EXCEPTION" "results/logcat/${name}.txt" | grep -q "$pkg"; then crash=YES; else crash=NO; fi
    adb shell am force-stop "$pkg" >/dev/null 2>&1 || true
  fi
  if [ "$inst" = OK ] && [ "$launch" = OK ] && [ "$alive" = YES ] && [ "$crash" = NO ]; then verdict=WORKED; else verdict="NOT worked"; fail=1; fi
  echo "| $name | ${pkg:-unknown} | $inst | $launch | $alive | $crash | $verdict |" >> "$SUMMARY"
  echo "$name: $verdict (pkg=${pkg:-unknown} install=$inst launch=$launch alive=$alive crash=$crash)"
done
cat "$SUMMARY"
exit $fail
