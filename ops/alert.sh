#!/usr/bin/env bash
# Мост тревог 853. Холостой прогон (биржа закрыта, не тот час) ничего не доказывает: после вчерашней беды он не должен говорить «прогон снова проходит».
# Такой прогон оставляет в файле idle свой номер запуска; systemd передаёт тот же номер сюда.
set -u
f=${S853_STATE:-/var/lib/strategy853}/idle; bridge=${S853_BRIDGE:-/usr/local/sbin/dash-alert}
if [[ ${SERVICE_RESULT:-} == success && -n ${INVOCATION_ID:-} && -f $f && ! -L $f && "$(head -c 64 "$f")" == "$INVOCATION_ID" ]]; then exit 0; fi
exec "$bridge" "$1"
