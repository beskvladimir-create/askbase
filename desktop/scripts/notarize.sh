#!/usr/bin/env bash
# Отправляет подписанный .app или .dmg в нотариальную службу Apple, ждёт вердикт
# и прикрепляет талон, чтобы macOS принимала файл без обращения к сети.
# Приложение перед этим зипуется, так требует служба.
#
#   scripts/notarize.sh dist/Askbase.app
#   scripts/notarize.sh dist/Askbase-0.1.2-macos-arm64.dmg
#
# Профиль с учётными данными создаётся один раз:
#   xcrun notarytool store-credentials askbase --apple-id <Apple ID> --team-id 93VF38C6GZ
# Пароль приложения берётся на appleid.apple.com и в репозиторий не кладётся.
# Профиль pii-roundtrip подходит тоже, команда разработчика та же:
#   NOTARY_PROFILE=pii-roundtrip scripts/notarize.sh ...
#
# Дополнительные ключи notarytool передаются через NOTARY_ARGS, например
# NOTARY_ARGS=--no-s3-acceleration, когда загрузка отваливается по времени.
set -euo pipefail
TARGET="${1:?укажите .app или .dmg}"
PROFILE="${NOTARY_PROFILE:-askbase}"

if ! xcrun notarytool history --keychain-profile "$PROFILE" >/dev/null 2>&1; then
  cat >&2 <<EOF
нет профиля notarytool «${PROFILE}». Создайте один раз:
  xcrun notarytool store-credentials ${PROFILE} --apple-id <Apple ID> --team-id 93VF38C6GZ
или возьмите существующий:
  NOTARY_PROFILE=pii-roundtrip ${0} ${TARGET}
EOF
  exit 1
fi

UPLOAD="$TARGET"
if [[ "$TARGET" == *.app ]]; then
  UPLOAD="$(mktemp -d)/$(basename "$TARGET" .app).zip"
  ditto -c -k --keepParent "$TARGET" "$UPLOAD"
fi

OUT="$(xcrun notarytool submit "$UPLOAD" --keychain-profile "$PROFILE" ${NOTARY_ARGS:-} --wait 2>&1)" || true
echo "$OUT"
if ! grep -q "status: Accepted" <<< "$OUT"; then
  echo "нотаризация не прошла. Журнал: xcrun notarytool log <id> --keychain-profile $PROFILE" >&2
  exit 1
fi

xcrun stapler staple "$TARGET"
[[ "$UPLOAD" != "$TARGET" ]] && rm -f "$UPLOAD"
echo "нотаризовано и талон прикреплён: $TARGET"
