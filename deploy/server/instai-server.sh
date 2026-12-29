#!/usr/bin/env bash
# فارسی: نصب، به‌روزرسانی، شروع، توقف و وضعیتِ InstAI روی سرورِ لینوکسیِ کوچک (حالتِ سبک: بدونِ GPU). با root اجرا می‌شود و تکرارش بی‌خطر است؛
# هر مرحله پیش از انجام می‌بیند چه چیزی از قبل هست. راهنمای فارسی: deploy/server/README-fa.md و docs/SERVER-LIGHT-fa.md.
# InstAI on a small shared Linux server (light mode: web only, no GPU). One script: install, update, start, stop, status.
# Persian guide: deploy/server/README-fa.md. Run as root. Safe to run again (every step checks what is already there).
#
#   INSTAI_SRC=/path/to/git/checkout  INSTAI_PUBLIC_HOST=<server address>  bash instai-server.sh install
#   INSTAI_SRC=/path/to/git/checkout  bash instai-server.sh update     # deploys the committed HEAD of INSTAI_SRC
#   bash instai-server.sh status | stop | start
#   bash instai-server.sh connect [--code]     # the site starts making things on a paired processing PC; --code prints a one-time pairing code
#   bash instai-server.sh disconnect           # back to light mode (view and edit only); the pairing stays
#
# What it makes (nothing else on the server is touched):
#   user instai | /opt/instai-app (code, read-only for instai) | /opt/instai-venv | /var/lib/instai (data) | /etc/instai (env) | /etc/instai-web (tls)
#   systemd: instai-web.service + 2 nm_insight timers (the GeoIP refresh is the server-wide nm-insight-geoip.timer) | nginx: ONE extra vhost file | ufw: ONE rule for the public port
#   /root/instai-credentials.txt (root only): the login for the page and for the admin.
set -euo pipefail

APP=/opt/instai-app
VENV=/opt/instai-venv
DATA=/var/lib/instai
CONF=/etc/instai
WEBC=/etc/instai-web      # what nginx must read (its worker runs as another user): the password file and the certificate
ENVF=$CONF/instai.env
REMOTE=$CONF/remote.env   # exists = the site is connected to a processing PC (docs/SERVER-LIGHT-fa.md, 2b)
CRED=/root/instai-credentials.txt
SRC=${INSTAI_SRC:-}
PUBHOST=${INSTAI_PUBLIC_HOST:-}
PUBPORT=${INSTAI_PUBLIC_PORT:-8770}
INTPORT=${INSTAI_INTERNAL_PORT:-8771}
# the newest nm_insight wheel (>= 1.1.1: it sends big bodies without keepalive and shares one GeoIP file); NM_INSIGHT_WHEEL overrides
WHEEL=${NM_INSIGHT_WHEEL:-$(ls -1 /opt/nm-insight/dist/nm_insight-*-py3-none-any.whl 2>/dev/null | sort -V | tail -1)}
SHARED_GEOIP=${SHARED_GEOIP:-/var/lib/nm-insight-geoip/dbip-city-lite.mmdb}   # one GeoIP file for all projects on the server, refreshed by ONE timer (nm-insight-geoip.timer)
NGINX_BIN=${NGINX_BIN:-/www/server/nginx/sbin/nginx}
NGINX_CONF=${NGINX_CONF:-/www/server/nginx/conf/nginx.conf}
VHOST_DIR=${VHOST_DIR:-/www/server/panel/vhost/nginx}
VHOST=$VHOST_DIR/zz-instai.conf
HEAVY_LOCK=${HEAVY_LOCK:-/root/nm-heavy.lock}
MIN_FREE_MB=${MIN_FREE_MB:-1500}
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

# فارسی: پیامِ روندِ کار را با پیشوندِ [instai] چاپ می‌کند.
say() { echo "[instai] $*"; }
# فارسی: پیامِ خطا را چاپ می‌کند و اسکریپت را با کدِ ۱ تمام می‌کند.
die() { echo "[instai] ERROR: $*" >&2; exit 1; }

# فارسی: اگر با root اجرا نشده باشد خطا می‌دهد.
need_root() { [ "$(id -u)" = 0 ] || die "run as root"; }

# a random token without a pipe that could end in SIGPIPE (set -o pipefail)
# فارسی: رشتهٔ تصادفیِ امن (بدونِ لوله‌ای که با pipefail بشکند) برای رمزها می‌سازد.
rand() { openssl rand -base64 "${1:-18}" | tr -d '/+=\n'; }

# فارسی: فضای آزادِ دیسکِ یک مسیر را به مگابایت چاپ می‌کند.
free_mb() { df --output=avail -BM "$1" | tail -1 | tr -dc '0-9'; }

# run manage.py as the instai user with the same environment the service has
# فارسی: دستورِ manage.py را با کاربرِ instai و همان محیطِ سرویس اجرا می‌کند.
manage() { runuser -u instai -- bash -c "set -a; . $ENVF; [ -f $REMOTE ] && . $REMOTE; set +a; export PYTHONPYCACHEPREFIX=$DATA/pycache; cd $APP && $VENV/bin/python manage.py $*"; }

# فارسی: اگر فضای آزادِ /opt کمتر از MIN_FREE_MB باشد خطا می‌دهد (دیسکِ سرور تنگ است).
check_disk() {
  local f; f=$(free_mb /opt)
  [ "$f" -ge "$MIN_FREE_MB" ] || die "only ${f} MB free on /opt (need $MIN_FREE_MB); free some space first"
}

# فارسی: کاربرِ سیستمیِ بدونِ ورودِ instai و پوشه‌های داده/تنظیمات را (اگر نیستند) می‌سازد.
make_user() {
  id instai >/dev/null 2>&1 || useradd --system --home-dir "$DATA" --shell /usr/sbin/nologin instai
  install -d -o instai -g instai -m 750 "$DATA" "$DATA/data" "$DATA/pycache"
  install -d -o root -g instai -m 750 "$CONF"
}

# put the COMMITTED code of INSTAI_SRC (git archive of HEAD, no .git, no data) into /opt/instai-app, atomically
# فارسی: کدِ commitشدهٔ INSTAI_SRC را (git archive) اتمی در /opt/instai-app می‌گذارد؛ پوشهٔ داده را دست نمی‌زند.
deploy_code() {
  [ -n "$SRC" ] && [ -d "$SRC" ] || die "set INSTAI_SRC to a git checkout"
  local rev; rev=$(git -C "$SRC" rev-parse --short HEAD)
  rm -rf "$APP.new"; mkdir -p "$APP.new"
  git -C "$SRC" archive HEAD | tar -x -C "$APP.new"
  echo "$rev" > "$APP.new/DEPLOYED-REV"
  chown -R root:root "$APP.new"; chmod -R go-w "$APP.new"
  if [ -d "$APP" ]; then rm -rf "$APP.old"; mv "$APP" "$APP.old"; fi
  mv "$APP.new" "$APP"
  rm -rf "$APP.old"
  say "code $rev deployed to $APP"
}

# the venv holds only what the running app needs (no pytest, no Playwright); heavy installs wait for the shared lock
# فارسی: محیطِ مجازیِ پایتون را می‌سازد و requirements و wheelِ تازه‌ترین nm_insight را (با سنجشِ SHA-256) زیرِ قفلِ سنگین نصب می‌کند.
make_venv() {
  [ -x "$VENV/bin/python" ] || python3 -m venv "$VENV"
  [ -f "$WHEEL" ] || die "nm_insight wheel not found: $WHEEL"
  local sums; sums="$(dirname "$WHEEL")/SHA256SUMS"
  if [ -f "$sums" ]; then (cd "$(dirname "$WHEEL")" && grep " $(basename "$WHEEL")\$" SHA256SUMS | sha256sum -c -) || die "wheel checksum mismatch"; fi
  flock -w 3600 "$HEAVY_LOCK" bash -c "cd $APP && $VENV/bin/pip install --no-cache-dir --disable-pip-version-check -q -r requirements.txt '$WHEEL'"
  "$VENV/bin/pip" check || true
}

# فارسی: اگر فایلِ تنظیمات نیست آن را از الگو با کلیدِ مخفیِ تازه می‌سازد؛ وگرنه دست نمی‌زند.
write_env() {
  if [ -f "$ENVF" ]; then say "env file kept: $ENVF"; return; fi
  [ -n "$PUBHOST" ] || die "set INSTAI_PUBLIC_HOST (the address people type in the browser)"
  sed -e "s|__SECRET__|$(openssl rand -hex 32)|" -e "s|__PUBHOST__|$PUBHOST|g" -e "s|__PUBPORT__|$PUBPORT|g" \
      -e "s|^INSTAI_PORT=.*|INSTAI_PORT=$INTPORT|" "$APP/deploy/server/instai.env.example" > "$ENVF"
  chown root:instai "$ENVF"; chmod 640 "$ENVF"
  say "env file created: $ENVF"
}

# the login: Django users (instai/core/site_login.py): "instai" opens the site, "owner" also opens /admin/, where every password is changed
# فارسی: کاربرِ سایت و مدیر را می‌سازد و رمزِ اولشان را در /root/instai-credentials.txt می‌نویسد (فقط root)؛ بعد از آن رمزها از /admin/ عوض می‌شوند.
make_credentials() {
  [ -f "$CRED" ] && { say "credentials kept: $CRED"; return; }
  local bu=instai bp au=owner ap out
  bp=$(rand 18)
  out=$(manage instai_insight_setup --admin-user "$au")
  ap=$(echo "$out" | sed -n 's/^ADMIN_PASSWORD=//p')
  [ -n "$ap" ] || die "the admin user '$au' already exists but $CRED is missing: set a new password with  manage changepassword $au  and write the file by hand"
  web_dir
  printf '%s:%s\n' "$bu" "$(printf '%s\n' "$bp" | openssl passwd -apr1 -stdin)" | manage instai_site_user --from-htpasswd
  umask 077
  cat > "$CRED" <<EOT
InstAI (server, light mode) - logins. Keep this file private (root only).

Page address : https://$PUBHOST:$PUBPORT/
  (the browser warns once because the certificate is self-signed: Advanced -> Continue)
1) Site                     : user $bu   password $bp
2) Site + management (/admin/): user $au   password $ap
These are the FIRST passwords; change them in /admin/ -> users. This file is not updated.
EOT
  chmod 600 "$CRED"
  say "credentials written to $CRED"
}

# the folder nginx reads: group = the nginx worker's group (aaPanel: www). An older install kept these files under /etc/instai,
# which nginx cannot enter (the first login then answered 500): they are moved here, then owner/mode are set again (safe to repeat).
# فارسی: پوشه‌ای را که nginx می‌خواند (رمز و گواهی) با گروه و دسترسیِ درست می‌سازد و فایل‌های قدیمی را به آنجا می‌آورد.
web_dir() {
  local grp=www; getent group www >/dev/null || grp=root
  install -d -o root -g "$grp" -m 750 $WEBC $WEBC/tls $WEBC/updating
  # فارسی: صفحهٔ «در حال به‌روزرسانی»؛ بیرون از پوشهٔ برنامه است، چون همان پوشه موقعِ به‌روزرسانی عوض می‌شود
  if [ -f "$APP/deploy/server/instai-updating.html" ]; then install -o root -g "$grp" -m 640 "$APP/deploy/server/instai-updating.html" $WEBC/updating/; fi
  if [ -f $CONF/htpasswd ]; then mv $CONF/htpasswd $WEBC/htpasswd; fi
  if [ -f $CONF/tls/instai.crt ]; then mv $CONF/tls/instai.crt $CONF/tls/instai.key $WEBC/tls/; rmdir $CONF/tls 2>/dev/null || true; fi
  if [ -f $WEBC/htpasswd ]; then chown root:"$grp" $WEBC/htpasswd; chmod 640 $WEBC/htpasswd; fi
  if [ -f $WEBC/tls/instai.key ]; then chown root:"$grp" $WEBC/tls/instai.key; chmod 640 $WEBC/tls/instai.key; fi
  return 0
}

# فارسی: اگر گواهی نیست یک گواهیِ خودامضا (۸۲۵ روز، با SAN) می‌سازد.
make_tls() {
  web_dir
  [ -f $WEBC/tls/instai.crt ] && return
  local san
  if [[ "$PUBHOST" =~ ^[0-9.]+$ ]]; then san="IP:$PUBHOST"; else san="DNS:$PUBHOST"; fi
  openssl req -x509 -newkey rsa:2048 -nodes -days 825 -subj "/CN=$PUBHOST" -addext "subjectAltName=$san" \
      -keyout $WEBC/tls/instai.key -out $WEBC/tls/instai.crt 2>/dev/null
  web_dir
  say "self-signed certificate created"
}

# فارسی: واحدهای systemd را نصب می‌کند؛ تایمرِ GeoIPِ خودِ InstAI فقط وقتی می‌ماند که فایلِ مشترک نیست.
install_units() {
  local u
  for u in instai-web.service instai-worker.service instai-insight-minutely.service instai-insight-minutely.timer instai-insight-nightly.service \
           instai-insight-nightly.timer instai-insight-geoip.service instai-insight-geoip.timer; do
    install -m 644 "$APP/deploy/server/$u" /etc/systemd/system/$u
  done
  systemctl daemon-reload
}

# ONE extra vhost file; nginx is tested before the reload and the file is removed again when the test fails
# فارسی: فایلِ vhost را از الگو می‌نویسد، nginx را می‌سنجد و بازبارگذاری می‌کند؛ اگر سنجش رد شد فایل برداشته می‌شود؛ و پورت را در ufw باز می‌کند.
install_nginx() {
  [ -x "$NGINX_BIN" ] || { say "nginx binary not found ($NGINX_BIN): vhost skipped"; return; }
  sed -e "s|__PUBPORT__|$PUBPORT|g" -e "s|__INTPORT__|$INTPORT|g" "$APP/deploy/server/nginx-instai.conf" > "$VHOST"
  if "$NGINX_BIN" -t -c "$NGINX_CONF" >/dev/null 2>&1; then
    "$NGINX_BIN" -s reload -c "$NGINX_CONF"
    say "nginx vhost $VHOST active on :$PUBPORT"
  else
    rm -f "$VHOST"
    "$NGINX_BIN" -t -c "$NGINX_CONF" || true
    die "nginx -t failed; the vhost was removed again and nothing was reloaded"
  fi
  if command -v ufw >/dev/null 2>&1 && ufw status 2>/dev/null | grep -q "Status: active"; then
    ufw status | grep -qE "^$PUBPORT/tcp" || ufw allow "$PUBPORT/tcp" comment 'InstAI (https + login)' >/dev/null
    say "ufw: port $PUBPORT is open"
  fi
}

# before 0.39 the site password lived in nginx: its users become Django users with the same password (once; a user that exists is left alone)
# فارسی: کاربرهای فایلِ رمزِ قدیمیِ nginx را با همان رمز به جنگو می‌برد و فایل را کنار می‌گذارد؛ برگشت: نامش را به htpasswd برگردانید.
move_site_users() {
  [ -f $WEBC/htpasswd ] || return 0
  manage instai_site_user --from-htpasswd < $WEBC/htpasswd || die "the site users could not be moved; nginx still asks for the password"
}

# فارسی: migrate، ساختِ داده‌های اولیهٔ بخشِ بازدید و collectstatic را اجرا می‌کند.
# `--clear`: پوشهٔ staticfiles فقط خروجیِ collectstatic است؛ بدونِ آن فایلی که از کد برداشته شده (مثلاً keepalive-fix.js) همچنان سرو می‌شد.
migrate_and_setup() {
  manage migrate --noinput
  manage instai_insight_setup
  manage collectstatic --noinput --clear -v 0
}

# فارسی: تا ۱۲۰ ثانیه منتظرِ جوابِ /api/health می‌ماند؛ نشد لاگ را نشان می‌دهد و خطا می‌دهد.
wait_healthy() {
  local i
  for i in $(seq 1 60); do
    if curl -fsS -m 3 "http://127.0.0.1:$INTPORT/api/health" >/dev/null 2>&1; then say "healthy"; return 0; fi
    sleep 2
  done
  journalctl -u instai-web -n 30 --no-pager || true
  die "the service did not become healthy"
}

# nothing may be readable without a login; checked from outside nginx every time
# فارسی: بی ورود باید ۴۰۱ بیاید؛ نیامد یعنی سایت باز مانده است: سرویس می‌ایستد.
check_gate() {
  local c; c=$(curl -sk -o /dev/null -m 15 -w '%{http_code}' "https://127.0.0.1:$PUBPORT/api/pages")
  [ "$c" = 401 ] && { say "login gate: on"; return 0; }
  systemctl stop instai-web.service; die "the site answered $c without a login (expected 401); the service was stopped"
}

# the switch of the connected site: one small file of its own, read by the web and the worker service
# فارسی: سایت را به سیستمِ پردازش وصل می‌کند: کلید را می‌نویسد، سایت و کارگر را بالا می‌آورد؛ با --code کدِ جفت‌سازی هم چاپ می‌شود. نشد ⇐ برمی‌گردد.
cmd_connect() {
  need_root
  printf '%s\n' "# InstAI is connected to a processing PC (written by instai-server.sh connect; 'disconnect' removes it)" "INSTAI_REMOTE_GPU=1" > "$REMOTE"; chmod 644 "$REMOTE"
  install_units
  systemctl restart instai-web.service
  if ! (wait_healthy; check_gate); then rm -f "$REMOTE"; systemctl restart instai-web.service; die "the connected mode did not start; the site is in light mode again"; fi
  systemctl enable --now instai-worker.service; systemctl restart instai-worker.service
  say "connected mode on"
  if [ "${1:-}" = --code ]; then manage instai_pair; fi
}

# فارسی: به حالتِ سبک برمی‌گردد (فقط دیدن و ویرایش)؛ کارهای صف و جفت‌سازی می‌مانند.
cmd_disconnect() {
  need_root; systemctl disable --now instai-worker.service 2>/dev/null || true
  rm -f "$REMOTE"; systemctl restart instai-web.service; wait_healthy; check_gate; say "light mode again"
}

# فارسی: نصبِ کامل: کاربر، کد، محیط، تنظیمات، migrate، رمزها، گواهی، سرویس‌ها، nginx.
cmd_install() {
  need_root; check_disk; make_user; deploy_code; make_venv; write_env
  chown -R instai:instai "$DATA"
  migrate_and_setup
  make_credentials
  make_tls
  install_units
  systemctl enable --now instai-web.service instai-insight-minutely.timer instai-insight-nightly.timer
  [ -s "$SHARED_GEOIP" ] || systemctl enable --now instai-insight-geoip.timer
  wait_healthy
  install_nginx
  check_gate
  say "done. logins: $CRED"
}

# فارسی: به‌روزرسانی: کدِ تازه، محیط، migrate، ری‌استارتِ سرویس، nginx؛ رمزها و داده دست نمی‌خورند.
cmd_update() {
  need_root; check_disk; deploy_code; make_venv
  migrate_and_setup
  move_site_users
  install_units
  # فارسی: اگر فایلِ GeoIPِ مشترک هست، تایمرِ GeoIPِ خودِ InstAI (که روی پوشهٔ مشترک اجازهٔ نوشتن ندارد) خاموش می‌شود؛ تنها به‌روزرسانی‌کننده nm-insight-geoip.timer است
  if [ -s "$SHARED_GEOIP" ]; then systemctl disable --now instai-insight-geoip.timer >/dev/null 2>&1 || true; fi
  systemctl restart instai-web.service
  wait_healthy
  if [ -f "$REMOTE" ]; then systemctl enable instai-worker.service 2>/dev/null; systemctl restart instai-worker.service; fi
  web_dir
  install_nginx
  bash "$APP/deploy/server/instai-domain.sh" --refresh
  check_gate
  if [ -f $WEBC/htpasswd ]; then mv $WEBC/htpasswd $WEBC/htpasswd.moved; fi
  say "updated"
}

case "${1:-}" in
  install) cmd_install ;;
  update) cmd_update ;;
  connect) cmd_connect "${2:-}" ;;
  disconnect) cmd_disconnect ;;
  start) need_root; if [ -f "$REMOTE" ]; then systemctl start instai-worker.service; fi; systemctl start instai-web.service instai-insight-minutely.timer instai-insight-nightly.timer; [ -s "$SHARED_GEOIP" ] || systemctl start instai-insight-geoip.timer ;;
  stop) need_root; systemctl stop instai-worker.service 2>/dev/null || true; systemctl stop instai-insight-minutely.timer instai-insight-nightly.timer instai-web.service; systemctl stop instai-insight-geoip.timer 2>/dev/null || true ;;
  status) systemctl --no-pager status instai-web.service | head -12; if [ -f "$REMOTE" ]; then systemctl --no-pager status instai-worker.service | head -12; fi; systemctl list-timers 'instai-*' --no-pager ;;
  *) echo "usage: INSTAI_SRC=... INSTAI_PUBLIC_HOST=... $0 install|update|connect [--code]|disconnect|start|stop|status"; exit 2 ;;
esac
