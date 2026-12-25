#!/usr/bin/env bash
# Панель 853 из суточной копии сервера. Сначала обычная установка (install.sh) — она ставит код, пользователя и таймеры; потом, от root:
#   bash /usr/local/lib/strategy853/ops/restore.sh <vps-ДАТА.tar.zst> <каталог неизменных данных (20*.npz, hour.csv.gz)>
# Меняет только /var/lib/strategy853. Прежнее состояние, если оно было, остаётся рядом: /var/lib/strategy853.before-ДАТА
set -euo pipefail
export LC_ALL=C.UTF-8
ARC=${1:?нужен архив}; HIST=${2:?нужен каталог неизменных данных}; ME=strategy853; VAR=/var/lib/$ME; LIB=/usr/local/lib/$ME; T=$(date -u +%Y%m%dT%H%M%SZ)
[[ $EUID == 0 ]] || { echo 'нужен root'; exit 1; }
[[ -d $LIB/.git && -f $HIST/2014.npz ]] || { echo 'нет кода панели или неизменных данных'; exit 1; }
systemctl stop "$ME-*.timer" "$ME@*.service"
[[ -d $VAR/store ]] && { mv "$VAR" "$VAR.before-$T"; echo "прежнее состояние: $VAR.before-$T"; }
tar --extract --zstd --file "$ARC" -C / var/lib/$ME
# ключ доступа к репозиторию в копию не входит: берём нынешний
[[ -d $VAR.before-$T/.ssh ]] && cp -a "$VAR.before-$T/.ssh" "$VAR/" || true
mkdir -p "$VAR/restore-src"; cp "$HIST"/20*.npz "$HIST"/hour.csv.gz "$VAR/restore-src/"
chown -R $ME:$ME "$VAR"; chmod 750 "$VAR"
# отдельным юнитом: файл настроек написан для systemd, а не для оболочки; потолок памяти здесь выше обычного — столбцы таблиц собираются один раз
systemd-run --wait --pipe --quiet --collect -p User=$ME -p Group=$ME -p EnvironmentFile=/usr/local/etc/$ME/env -p WorkingDirectory=$LIB -p MemoryMax=2500M -p Nice=15 --setenv=HOME=$VAR --setenv=PYTHONDONTWRITEBYTECODE=1 "$LIB/.venv/bin/python" "$LIB/ops/restore.py"
for t in morning closing opens close night check weekly monthly; do systemctl start $ME-$t.timer; done
echo 'таймеры включены; догнать пропущенное сразу: systemctl start strategy853@check'
