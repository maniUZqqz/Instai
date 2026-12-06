#!/bin/bash
# فارسی: پاک‌سازیِ «بازدیدکنندهٔ شبح» (یک نشستِ خالی کنارِ بازدیدکنندهٔ واقعی؛ رقابتِ بارِ اولِ nm_insight ۱٫۱٫۱ تا ۱٫۱٫۴) در InstAI (/opt/instai-app؛ سرویس با کاربرِ instai اجرا می‌شود).
#   بدونِ آرگومان   : فقط گزارشِ آزمایشی (هیچ چیز نوشته نمی‌شود)
#   --apply         : اول نسخهٔ پشتیبانِ sqlite3-backup در /root/backups/instai_lofix-$(date +%Y%m%d) ، سنجشِ آن، بعد حذفِ شبح‌ها با فرمانِ nm_insight_dedupe_visitors --ghosts
#   GHOST_GAP=10 ... : پنجرهٔ زمانیِ جفت (ثانیه؛ پیش‌فرضِ فرمان ۵)
# English: dry-run by default; --apply takes a consistent SQLite backup (sqlite3 backup API) first, verifies it, then removes the ghosts.
# هرگز rm نمی‌زند؛ فقط فایلِ پشتیبانِ تازه می‌سازد و روی فایلِ موجود نمی‌نویسد. بعد از اجرا هیچ سرویسی را ری‌استارت نمی‌کند (لازم نیست).
set -euo pipefail
DB="/var/lib/instai/data/db.sqlite3"
BKDIR="/root/backups/instai_lofix-$(date +%Y%m%d)"
GAP="${GHOST_GAP:-5}"

# فارسی: فرمانِ manage.py با کاربر و محیطِ همان سرویس (چون فایل‌های کنارِ دیتابیس نباید مالکِ root شوند)
manage() {
  runuser -u instai -- bash -c 'set -a; . /etc/instai/instai.env; set +a; export PYTHONPYCACHEPREFIX=/var/lib/instai/pycache; cd /opt/instai-app && exec /opt/instai-venv/bin/python manage.py "$@"' _ "$@"
}

# فارسی: پیش‌شرط: مهاجرت‌های nm_insight اعمال شده باشند (۱٫۱٫۴ دو مهاجرتِ تازه دارد: 0008 و 0009)؛ وگرنه فرمان «no such column» می‌دهد.
if manage showmigrations nm_insight 2>/dev/null | grep -q '\[ \]'; then
  echo "ERROR: nm_insight has unapplied migrations. Install the 1.1.5 wheel, then run: manage.py migrate nm_insight  (and only then this script)" >&2
  exit 1
fi

if [ "${1:-}" != "--apply" ]; then
  echo "== آزمایشی: چیزی نوشته نمی‌شود (برای اجرا: $0 --apply)"
  manage nm_insight_dedupe_visitors --ghosts --ghost-gap "$GAP"
  exit 0
fi

[ "$(id -u)" = 0 ] || { echo "ERROR: run as root" >&2; exit 1; }
mkdir -p "$BKDIR"
DEST="$BKDIR/db.sqlite3"
[ ! -e "$DEST" ] || { echo "ERROR: backup already exists, not overwritten: $DEST" >&2; exit 1; }
python3 - "$DB" "$DEST" <<'PY'
import sqlite3, sys
src = sqlite3.connect("file:%s?mode=ro" % sys.argv[1], uri=True)
dst = sqlite3.connect(sys.argv[2])
src.backup(dst)
ok = dst.execute("pragma integrity_check").fetchone()[0]
n_src = src.execute("select count(*) from nm_insight_visitor").fetchone()[0]
n_dst = dst.execute("select count(*) from nm_insight_visitor").fetchone()[0]
dst.close(); src.close()
print("backup ok: %s integrity=%s visitors(src/backup)=%s/%s" % (sys.argv[2], ok, n_src, n_dst))
if ok != "ok" or abs(n_src - n_dst) > 50:      # the live site may add a few rows while copying; far apart = something is wrong
    sys.exit("backup check failed")
PY
chmod 600 "$DEST"
manage nm_insight_dedupe_visitors --ghosts --apply --no-backup --ghost-gap "$GAP"
echo "== بعد از پاک‌سازی (باید شبحِ باقی‌مانده صفر باشد):"
manage nm_insight_dedupe_visitors --ghosts --ghost-gap "$GAP"
