#!/usr/bin/env bash
# Подписывает dist/Askbase.app сертификатом Developer ID с hardened runtime,
# как того требует нотаризация: сначала каждый вложенный файл Mach-O, потом сам
# бандл. Порядок важен, подпись бандла считает хеши того, что внутри.
#
#   scripts/sign_mac.sh [путь/к/Askbase.app]
#
# Личность берётся из SIGN_IDENTITY, по умолчанию та же, которой подписывается
# pii-roundtrip: одна команда разработчика, один сертификат.
#
# Запускать из обычного Терминала. Закрытый ключ лежит в связке ключей входа, и
# процессу вне сеанса пользователя он не виден: codesign тогда отвечает
# «no identity found», хотя сертификат на месте.
set -euo pipefail
cd "$(dirname "$0")/.."
APP="${1:-dist/Askbase.app}"
IDENTITY="${SIGN_IDENTITY:-Developer ID Application: Vladimir Beskorovainyi (93VF38C6GZ)}"
ENT="scripts/entitlements.plist"

[ -d "$APP" ] || { echo "нет сборки: $APP. Сначала: pyinstaller askbase.spec --noconfirm" >&2; exit 1; }
[ -f "$ENT" ] || { echo "нет файла прав: $ENT" >&2; exit 1; }

n=0
while IFS= read -r -d '' f; do
  if file -b "$f" | grep -q "Mach-O"; then
    codesign --force --timestamp --options runtime --sign "$IDENTITY" "$f"
    n=$((n + 1))
  fi
done < <(find "$APP/Contents" -type f ! -path "*/Contents/MacOS/Askbase" -print0)

codesign --force --timestamp --options runtime --entitlements "$ENT" --sign "$IDENTITY" "$APP"
codesign --verify --deep --strict "$APP"
echo "подписано вложенных файлов: $n, и сам бандл: $APP"
