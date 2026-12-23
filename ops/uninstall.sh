#!/usr/bin/env bash
# Откат установки 853 одной командой: sudo bash /usr/local/lib/strategy853/ops/uninstall.sh
# Таймеры и юниты снимаются, данные и дневник остаются в /var/lib/strategy853. С ключом --purge удаляется всё, и пользователь тоже.
set -uo pipefail
ME=strategy853; UD=/etc/systemd/system
[[ $EUID == 0 ]] || { echo 'нужен root'; exit 1; }
systemctl disable -q --now $(cd $UD && ls $ME-*.timer 2>/dev/null) 2>/dev/null
systemctl stop "$ME@*" 2>/dev/null
rm -f $UD/$ME-*.timer "$UD/$ME@.service"; rm -rf "$UD/$ME@.service.d"; systemctl daemon-reload; systemctl reset-failed "$ME@*" 2>/dev/null
echo 'таймеры и юниты сняты, данные на месте'
if [[ ${1:-} == --purge ]]; then userdel $ME; rm -rf /usr/local/etc/$ME /var/lib/$ME /usr/local/lib/$ME; echo 'данные, настройки и код удалены'; fi
