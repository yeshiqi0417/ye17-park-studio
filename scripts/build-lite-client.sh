#!/usr/bin/env bash
# 一键打包白标「Park Studio Lite」macOS 本地桌面客户端（内置静态 FFmpeg + 默认打开 4 步极简版 /lite）
# 用法：
#   BRAND_NAME="XX 创作台" CLOUD_API_URL="https://api.example.com" PARTNER_CODE="PARTNER1" ./scripts/build-lite-client.sh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DIST="${PARK_STUDIO_DIST:-$ROOT/dist-lite}"
BRAND_NAME="${BRAND_NAME:-Park Studio Lite}"
CLOUD_API_URL="${CLOUD_API_URL:-}"
PARTNER_CODE="${PARTNER_CODE:-PARK}"
BUNDLE_FFMPEG="${BUNDLE_FFMPEG:-1}"

APP="$DIST/${BRAND_NAME}.app"
DMG="$DIST/${BRAND_NAME// /-}.dmg"

echo "==> 准备白标 Lite 客户端构建目录：${DIST}（品牌：${BRAND_NAME}）"
rm -rf "$APP" "$DMG"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources/backend" "$APP/Contents/Resources/bin"

echo "==> 编译原生 Swift 桌面壳（macOS WKWebView）"
TMPBIN="$(mktemp -d)"
if swiftc -O -target arm64-apple-macos13.0 -framework Cocoa -framework WebKit -framework UniformTypeIdentifiers \
     "$ROOT/desktop/macos/ParkStudioApp.swift" -o "$TMPBIN/App-arm64" 2>/dev/null \
   && swiftc -O -target x86_64-apple-macos13.0 -framework Cocoa -framework WebKit -framework UniformTypeIdentifiers \
     "$ROOT/desktop/macos/ParkStudioApp.swift" -o "$TMPBIN/App-x86_64" 2>/dev/null \
   && command -v lipo >/dev/null 2>&1; then
  lipo -create "$TMPBIN/App-arm64" "$TMPBIN/App-x86_64" -output "$APP/Contents/MacOS/ParkStudio"
else
  swiftc -O -framework Cocoa -framework WebKit -framework UniformTypeIdentifiers \
    "$ROOT/desktop/macos/ParkStudioApp.swift" -o "$APP/Contents/MacOS/ParkStudio"
fi
rm -rf "$TMPBIN"

echo "==> 嵌入本地后端与极简版静态资源"
cp -R "$ROOT/src/park_studio" "$APP/Contents/Resources/backend/"
find "$APP/Contents/Resources/backend" -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true

if [[ "$BUNDLE_FFMPEG" == "1" ]]; then
  FF_SRC="$(command -v ffmpeg || true)"
  [[ -z "$FF_SRC" && -x "/Users/wendy/bin/ffmpeg" ]] && FF_SRC="/Users/wendy/bin/ffmpeg"
  if [[ -n "$FF_SRC" && -x "$FF_SRC" ]]; then
    cp "$FF_SRC" "$APP/Contents/Resources/bin/ffmpeg"
    chmod +x "$APP/Contents/Resources/bin/ffmpeg"
    echo "  ✓ 已内置本地 FFmpeg：$FF_SRC"
  else
    echo "  ! 未找到本机 ffmpeg，跳过内嵌（运行时将自动探测系统 ffmpeg）"
  fi
fi

cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>${BRAND_NAME}</string>
  <key>CFBundleDisplayName</key><string>${BRAND_NAME}</string>
  <key>CFBundleIdentifier</key><string>com.parkstudio.lite</string>
  <key>CFBundleVersion</key><string>0.8.0</string>
  <key>CFBundleShortVersionString</key><string>0.8.0</string>
  <key>CFBundleExecutable</key><string>ParkStudio</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>ParkStudioStartPath</key><string>/lite</string>
  <key>NSAppTransportSecurity</key>
  <dict><key>NSAllowsLocalNetworking</key><true/></dict>
</dict>
</plist>
PLIST

echo "✓ 构建完成：$APP"
if [[ -n "$CLOUD_API_URL" ]]; then
  echo "  提示：用户首次启动后可在「云端 / 白标」弹窗填入云端地址：$CLOUD_API_URL（渠道码：$PARTNER_CODE）"
fi
