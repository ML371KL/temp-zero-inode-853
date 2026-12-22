#!/usr/bin/env bash
# Установка и обновление панели 853 на сервере. От root: bash install.sh <коммит ветки main>
# Трогает только: пользователя strategy853, /usr/local/lib/strategy853, /usr/local/etc/strategy853, /var/lib/strategy853,
# /etc/systemd/system/strategy853*, /root/strategy853-install. Откат одной командой: bash /usr/local/lib/strategy853/ops/uninstall.sh
set -euo pipefail
export LC_ALL=C.UTF-8; umask 022
SHA=${1:?нужен коммит}; ME=strategy853; LIB=/usr/local/lib/$ME; ETC=/usr/local/etc/$ME; VAR=/var/lib/$ME; UD=/etc/systemd/system; LOG=/root/$ME-install
URL=https://github.com/ML371KL/temp-zero-inode-853.git
say() { printf '==> %s\n' "$*"; }
[[ $EUID == 0 ]] || { echo 'нужен root'; exit 1; }

# Бот 840 подаёт заявки: в эти часы по Нью-Йорку ничего не ставим.
m=$((10#$(TZ=America/New_York date +%H) * 60 + 10#$(TZ=America/New_York date +%M))); w=$(TZ=America/New_York date +%u)
if (( w <= 5 )) && { (( m >= 480 && m < 600 )) || (( m >= 930 && m < 990 )); }; then echo "сейчас $(TZ=America/New_York date +%H:%M) по Нью-Йорку — окно тишины, установка отложена"; exit 3; fi

mkdir -p "$LOG"; T=$(date -u +%Y%m%dT%H%M%SZ)
{ date -u; free -m; df -h /; systemctl list-timers --all --no-pager; systemctl list-units --failed --no-pager; } > "$LOG/before-$T.txt"
if compgen -G "$UD/$ME*" >/dev/null; then tar -czf "$LOG/units-$T.tgz" -C "$UD" $(cd "$UD" && ls -d $ME*); fi
[[ -d $LIB/.git ]] && git -C "$LIB" rev-parse HEAD > "$LOG/prev-sha" || true
say "снимок прежнего состояния: $LOG/before-$T.txt"

id $ME >/dev/null 2>&1 || useradd --system --home-dir "$VAR" --shell /usr/sbin/nologin --user-group $ME
install -d -m 755 -o root -g root "$LIB"; install -d -m 750 -o root -g $ME "$ETC"; install -d -m 750 -o $ME -g $ME "$VAR"
[[ -d $LIB/.git ]] || git clone -q "$URL" "$LIB"
for u in $(systemctl list-units --no-legend --plain "$ME@*" | awk '{print $1}'); do say "жду конца $u"; while [[ $(systemctl show -P ActiveState "$u") =~ ^(activating|active|deactivating)$ ]]; do sleep 3; done; done
git -C "$LIB" fetch -q origin main; git -C "$LIB" merge-base --is-ancestor "$SHA" origin/main || { echo 'коммита нет в main'; exit 1; }
git -C "$LIB" checkout -q --detach "$SHA"; say "код $(git -C "$LIB" log -1 --format='%h %s')"
[[ -x $LIB/.venv/bin/python ]] || python3 -m venv "$LIB/.venv"
"$LIB/.venv/bin/pip" install -q --disable-pip-version-check --no-cache-dir -r "$LIB/ops/requirements.txt"
chmod -R a+rX,go-w "$LIB"; runuser -u $ME -- "$LIB/.venv/bin/python" -c "import sys; sys.path[:0]=[\"$LIB/ops\"]; import run" || { echo "код не запускается от $ME"; exit 1; }
[[ -f $ETC/env ]] || { echo "нет $ETC/env — сначала настройки (ops/README.md)"; exit 1; }
chown root:$ME "$ETC/env"; chmod 640 "$ETC/env"
for f in "$LIB"/ops/systemd/*; do install -m 644 -o root -g root "$f" "$UD/"; done
systemd-analyze verify "$UD/$ME@morning.service" 2>&1 | grep -i "$ME" || true
systemctl daemon-reload
for t in morning closing close night check weekly monthly; do systemctl enable -q --now $ME-$t.timer; done
{ free -m; systemctl list-timers --all --no-pager; } > "$LOG/after-$T.txt"
say 'пропавшие таймеры (должно быть пусто):'; diff <(grep -o '[a-zA-Z0-9@._-]*\.timer' "$LOG/before-$T.txt" | sort -u) <(grep -o '[a-zA-Z0-9@._-]*\.timer' "$LOG/after-$T.txt" | sort -u) | grep '^<' || true
systemctl list-timers --no-pager "$ME*"
