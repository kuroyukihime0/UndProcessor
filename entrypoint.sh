#!/usr/bin/env bash
set -euo pipefail

# 同时兼容 PUID/PGID 与 Emby 风格的 UID/GID/GIDLIST
# 注意：必须使用 printenv 读取环境变量 UID/GID，避免 bash 内置只读变量 $UID 覆盖
ENV_UID="$(printenv UID 2>/dev/null || true)"
ENV_GID="$(printenv GID 2>/dev/null || true)"

TARGET_UID="${PUID:-${ENV_UID:-1026}}"
TARGET_GID="${PGID:-${ENV_GID:-100}}"
TARGET_GIDLIST="${GIDLIST:-}"
APP_PORT="${APP_PORT:-8080}"
DATA_DIR="${DATA_DIR:-/app/data}"

mkdir -p "${DATA_DIR}"

echo "[UndProcessor] Starting with UID=${TARGET_UID}, GID=${TARGET_GID}, GIDLIST=${TARGET_GIDLIST:-none}, PORT=${APP_PORT}"

if [ "${TARGET_UID}" = "0" ]; then
    exec uvicorn app.main:app --host 0.0.0.0 --port "${APP_PORT}"
fi

# 创建或复用主用户组
if ! getent group "${TARGET_GID}" >/dev/null 2>&1; then
    groupadd -g "${TARGET_GID}" appgroup
fi

# 创建或复用用户
if ! getent passwd "${TARGET_UID}" >/dev/null 2>&1; then
    useradd -u "${TARGET_UID}" -g "${TARGET_GID}" -M -s /usr/sbin/nologin appuser
fi

TARGET_USER="$(getent passwd "${TARGET_UID}" | cut -d: -f1)"

# 兼容 Emby 风格的附加组列表 GIDLIST（逗号分隔，例如 0,100,65537）
if [ -n "${TARGET_GIDLIST}" ]; then
    IFS=',' read -ra EXTRA_GIDS <<< "${TARGET_GIDLIST}"
    for gid in "${EXTRA_GIDS[@]}"; do
        gid="$(echo "${gid}" | tr -d '[:space:]')"
        if [ -z "${gid}" ] || ! [[ "${gid}" =~ ^[0-9]+$ ]]; then
            continue
        fi
        if ! getent group "${gid}" >/dev/null 2>&1; then
            groupadd -g "${gid}" "extragrp_${gid}" || true
        fi
        grp_name="$(getent group "${gid}" | cut -d: -f1 || true)"
        if [ -n "${grp_name}" ]; then
            usermod -aG "${grp_name}" "${TARGET_USER}" || true
        fi
    done
fi

chown -R "${TARGET_UID}:${TARGET_GID}" "${DATA_DIR}" || true

exec gosu "${TARGET_UID}:${TARGET_GID}" uvicorn app.main:app --host 0.0.0.0 --port "${APP_PORT}"
