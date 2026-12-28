#!/bin/sh
# تفعيل الـhook في النسخة دي. git مابينسخش إعدادات الـhook مع الـclone، فكل
# نسخة جديدة لازم تشغّلها مرة واحدة — وإلا الفحص موجود في الريبو ومش شغال.
set -e
ROOT="$(git rev-parse --show-toplevel)"
git -C "$ROOT" config core.hooksPath .githooks
chmod +x "$ROOT/.githooks/pre-commit"
echo "الـhook اتفعّل: $(git -C "$ROOT" config core.hooksPath)"
echo "اختبار سريع: python3 $ROOT/tools/secret_scan.py --staged"
