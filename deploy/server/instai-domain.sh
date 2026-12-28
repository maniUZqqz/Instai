#!/usr/bin/env bash
# فارسی: InstAI را روی یک زیردامنه با https می‌نشاند (مثلِ instai.example.ir). نشانیِ قبلی (IP و پورتِ 8770) همان‌طور که بود کار می‌کند.
# instai-domain.sh - put InstAI on a (sub)domain with a real certificate. The old address (https://IP:8770) keeps working.
#
#   instai-domain.sh instai.example.ir            install (or repair) it
#   instai-domain.sh instai.example.ir --dry-run  only show the final nginx file, change nothing
#   instai-domain.sh --rollback                   take the domain off again (the certificate stays)
#
# Steps: 1 the name must already point here (DNS)  2 a temporary port-80 vhost for Let's Encrypt  3 certbot (webroot, like the other sites)
#        4 the final vhost: 80 -> https, 443 -> InstAI behind the SAME login as port 8770  5 the host name is allowed in InstAI through
#        /etc/instai/domain.env (its own small file, read after instai.env; no secret is read or written)  6 a real check.
# If a step fails, everything this run changed is put back. It never touches another site's vhost.
set -euo pipefail
VHOST_DIR=${VHOST_DIR:-/www/server/panel/vhost/nginx}; VHOST=$VHOST_DIR/zz-instai-domain.conf
NGINX=${NGINX_BIN:-/www/server/nginx/sbin/nginx}; NCONF=${NGINX_CONF:-/www/server/nginx/conf/nginx.conf}
IP=${INSTAI_PUBLIC_HOST:-87.107.160.17}; PUBPORT=${INSTAI_PUBLIC_PORT:-8770}; INTPORT=${INSTAI_INTERNAL_PORT:-8771}
WEBROOT=/var/www/html; DENV=/etc/instai/domain.env; DROP=/etc/systemd/system/instai-web.service.d/domain.conf
BK=$(mktemp -d); DONE=0

say() { echo "[instai-domain] $*"; }
# فارسی: nginx را اول می‌آزماید و بعد بی‌وقفه بازخوانی می‌کند.
reload() { "$NGINX" -t -c "$NCONF" >"$BK/t" 2>&1 || { tail -4 "$BK/t"; return 1; }; "$NGINX" -s reload -c "$NCONF"; sleep 1; }
# فارسی: رونوشتِ سه فایلی که عوض می‌شوند؛ اگر کار نیمه ماند همان‌ها برمی‌گردند.
save() { for f in "$VHOST" "$DENV" "$DROP"; do if [ -e "$f" ]; then cp -a "$f" "$BK/$(basename "$f")"; fi; done; }
restore() { for f in "$VHOST" "$DENV" "$DROP"; do if [ -e "$BK/$(basename "$f")" ]; then cp -a "$BK/$(basename "$f")" "$f"; else rm -f "$f"; fi; done
  systemctl daemon-reload; systemctl restart instai-web || true; reload || true; }
finish() { rc=$?; if [ $rc -ne 0 ] && [ "$DONE" = 1 ]; then say "failed; putting everything back"; restore; fi; rm -rf "$BK"; exit $rc; }
trap finish EXIT

boot_vhost() { cat <<V
server {
    listen 80;
    server_name $1;
    location ^~ /.well-known/acme-challenge/ { root $WEBROOT; default_type "text/plain"; allow all; }
    location / { return 404; }
}
V
}

final_vhost() { cat <<V
# InstAI on its own domain: http goes to https; https asks for the same login as port $PUBPORT (InstAI itself has no login page).
# Written by deploy/server/instai-domain.sh; zz-instai.conf (IP and port $PUBPORT) is separate and unchanged.
server {
    listen 80;
    server_name $1;
    server_tokens off;
    location ^~ /.well-known/acme-challenge/ { root $WEBROOT; default_type "text/plain"; allow all; }
    location / { return 301 https://\$host\$request_uri; }
}
server {
    listen 443 ssl;
    http2 on;
    server_name $1;
    server_tokens off;
    ssl_certificate     /etc/letsencrypt/live/$1/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/$1/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;

    error_page 401 @instai_login;
    client_max_body_size 20m;
    add_header X-Content-Type-Options nosniff always;
    add_header Referrer-Policy strict-origin-when-cross-origin always;
    add_header X-Robots-Tag "noindex, nofollow" always;

    auth_basic           "InstAI";
    auth_basic_user_file /etc/instai-web/htpasswd;

    access_log /www/wwwlogs/instai-domain.log;
    error_log  /www/wwwlogs/instai-domain.error.log;

    # no apostrophes and no dollar signs inside the text (nginx would read them)
    location @instai_login {
        auth_basic off;
        default_type text/html;
        charset utf-8;
        return 401 '<!doctype html><html lang="fa" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>InstAI - ورود</title></head><body style="font-family:Tahoma,Arial,sans-serif;max-width:36em;margin:2.5em auto;padding:0 1em;line-height:2"><h2>InstAI روشن است - فقط ورود لازم است</h2><p>برنامه کار می‌کند؛ این صفحه فقط برای ورود است. نام کاربری <b>instai</b> و رمزِ خودتان را در پنجرهٔ ورود بنویسید.</p><p>اگر پنجره بسته شد یا رمز اشتباه بود، <a href="/">اینجا را بزنید</a>.</p></body></html>';
    }

    location / {
        proxy_pass http://127.0.0.1:$INTPORT;
        proxy_set_header Host \$http_host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto https;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_read_timeout 120s;
        proxy_send_timeout 120s;
    }
}
V
}

[ "$(id -u)" = 0 ] || { say "run as root"; exit 1; }
case "${1:-}" in
  --rollback) save; rm -f "$VHOST" "$DENV" "$DROP"; systemctl daemon-reload; systemctl restart instai-web; reload; say "the domain is off; https://$IP:$PUBPORT still works"; exit 0 ;;
  ""|-*) sed -n 2,9p "$0"; exit 2 ;;
esac
D=$(echo "$1" | tr 'A-Z' 'a-z')
[[ "$D" =~ ^[a-z0-9-]+(\.[a-z0-9-]+)+$ ]] || { say "not a domain name: $1"; exit 2; }
if [ "${2:-}" = --dry-run ]; then final_vhost "$D"; exit 0; fi
if grep -lE "server_name[^;]*\b${D//./\\.}\b" "$VHOST_DIR"/*.conf 2>/dev/null | grep -v "^$VHOST$"; then say "another site already uses $D"; exit 1; fi
got=$(dig +short +time=5 A "$D" @1.1.1.1 | tail -1)
[ "$got" = "$IP" ] || { say "DNS: $D is '${got:-nothing}' and not $IP yet; nothing changed"; exit 3; }

save; DONE=1
if ! openssl x509 -checkend 1209600 -noout -in "/etc/letsencrypt/live/$D/cert.pem" >/dev/null 2>&1; then
  say "certificate for $D"
  boot_vhost "$D" > "$VHOST"; chmod 600 "$VHOST"; reload
  certbot certonly --webroot -w "$WEBROOT" -d "$D" --non-interactive --agree-tos --keep-until-expiring 2>&1 | tail -4
  [ -s "/etc/letsencrypt/live/$D/fullchain.pem" ]
fi
mkdir -p "$(dirname "$DROP")"
printf '%s\n' "# the addresses InstAI answers to (written by instai-domain.sh; read after instai.env)" "INSTAI_ALLOWED_HOSTS=$IP,$D" "INSTAI_PUBLIC_ORIGINS=https://$IP:$PUBPORT,https://$D" > "$DENV"; chmod 644 "$DENV"
printf '%s\n' "[Service]" "EnvironmentFile=-$DENV" > "$DROP"
systemctl daemon-reload; systemctl restart instai-web
final_vhost "$D" > "$VHOST"; chmod 600 "$VHOST"; reload
ok=0; for _ in $(seq 1 30); do [ "$(curl -s -o /dev/null -m 8 -w '%{http_code}' -H "Host: $D" -H 'X-Forwarded-Proto: https' "http://127.0.0.1:$INTPORT/")" = 200 ] && { ok=1; break; }; sleep 2; done
[ $ok = 1 ] || { say "InstAI does not answer for $D"; exit 1; }
c1=$(curl -s -o /dev/null -m 10 -w '%{http_code}' --resolve "$D:443:127.0.0.1" "https://$D/"); c2=$(curl -s -o /dev/null -m 10 -w '%{http_code} %{redirect_url}' --resolve "$D:80:127.0.0.1" "http://$D/x")
c3=$(curl -sk -o /dev/null -m 10 -w '%{http_code}' "https://127.0.0.1:$PUBPORT/")
say "https=$c1 (401 = asks for the login)  http=$c2  old port=$c3"
[ "$c1" = 401 ] && [ "$c2" = "301 https://$D/x" ] && [ "$c3" = 401 ] || { say "the check failed"; exit 1; }
say "DONE https://$D"
