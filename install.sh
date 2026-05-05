#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

OSK_SRC="${SCRIPT_DIR}/osk.py"
DESKTOP_SRC="${SCRIPT_DIR}/osk.desktop"
RULES_SRC="${SCRIPT_DIR}/kwinrulesrc"

BIN_DIR="${HOME}/.local/bin"
APP_DIR="${HOME}/.local/share/applications"
CONFIG_DIR="${HOME}/.config"
KWIN_RULES_FILE="${CONFIG_DIR}/kwinrulesrc"

require_file() {
    local path="$1"
    if [[ ! -f "${path}" ]]; then
        echo "缺少文件: ${path}" >&2
        exit 1
    fi
}

extract_first_rule_id() {
    local file="$1"
    awk '
        /^\[/ {
            section = substr($0, 2, length($0) - 2)
            if (section != "General") {
                print section
                exit
            }
        }
    ' "${file}"
}

extract_key_from_section() {
    local file="$1"
    local section="$2"
    local key="$3"
    awk -F= -v section="${section}" -v key="${key}" '
        $0 == "[" section "]" { in_section = 1; next }
        /^\[/ && in_section { exit }
        in_section && $1 == key {
            print substr($0, index($0, "=") + 1)
            exit
        }
    ' "${file}"
}

rule_section_exists() {
    local file="$1"
    local section="$2"
    grep -Fqx "[${section}]" "${file}"
}

rule_metadata_exists() {
    local file="$1"
    local description="$2"
    local wmclass="$3"
    awk -v description="${description}" -v wmclass="${wmclass}" '
        function flush_section() {
            if (section != "" && section != "General" &&
                section_description == description &&
                section_wmclass == wmclass) {
                found = 1
            }
        }

        /^\[/ {
            flush_section()
            section = substr($0, 2, length($0) - 2)
            section_description = ""
            section_wmclass = ""
            next
        }

        /^Description=/ && section != "General" {
            section_description = substr($0, index($0, "=") + 1)
            next
        }

        /^wmclass=/ && section != "General" {
            section_wmclass = substr($0, index($0, "=") + 1)
            next
        }

        END {
            flush_section()
            exit(found ? 0 : 1)
        }
    ' "${file}"
}

get_general_rules() {
    local file="$1"
    awk -F= '
        $0 == "[General]" { in_general = 1; next }
        /^\[/ && in_general { exit }
        in_general && $1 == "rules" {
            gsub(/[[:space:]]/, "", $2)
            print $2
            exit
        }
    ' "${file}"
}

get_all_rule_ids() {
    local file="$1"
    awk '
        /^\[/ {
            section = substr($0, 2, length($0) - 2)
            if (section != "General") {
                sections[++count] = section
            }
        }

        END {
            for (i = 1; i <= count; i++) {
                printf "%s", sections[i]
                if (i < count) {
                    printf ","
                }
            }
            printf "\n"
        }
    ' "${file}"
}

has_general_section() {
    local file="$1"
    grep -Fqx "[General]" "${file}"
}

contains_csv_item() {
    local csv="$1"
    local item="$2"
    [[ ",${csv}," == *",${item},"* ]]
}

count_csv_items() {
    local csv="$1"
    awk -v csv="${csv}" '
        BEGIN {
            n = split(csv, parts, ",")
            count = 0
            for (i = 1; i <= n; i++) {
                if (parts[i] != "") {
                    count++
                }
            }
            print count
        }
    '
}

update_general_section() {
    local file="$1"
    local rule_id="$2"
    local current_rules new_rules new_count tmp_file

    if has_general_section "${file}"; then
        current_rules="$(get_general_rules "${file}")"
    else
        current_rules="$(get_all_rule_ids "${file}")"
    fi

    if [[ -n "${current_rules}" ]] && contains_csv_item "${current_rules}" "${rule_id}"; then
        new_rules="${current_rules}"
    elif [[ -n "${current_rules}" ]]; then
        new_rules="${current_rules},${rule_id}"
    else
        new_rules="${rule_id}"
    fi

    new_count="$(count_csv_items "${new_rules}")"
    tmp_file="$(mktemp)"

    if ! has_general_section "${file}"; then
        {
            printf '[General]\n'
            printf 'count=%s\n' "${new_count}"
            printf 'rules=%s\n' "${new_rules}"
            printf '\n'
            cat "${file}"
        } > "${tmp_file}"

        mv "${tmp_file}" "${file}"
        return
    fi

    awk -v new_count="${new_count}" -v new_rules="${new_rules}" '
        BEGIN {
            in_general = 0
            saw_general = 0
            wrote_count = 0
            wrote_rules = 0
        }

        $0 == "[General]" {
            saw_general = 1
            in_general = 1
            print
            next
        }

        in_general && /^\[/ {
            if (!wrote_count) {
                print "count=" new_count
            }
            if (!wrote_rules) {
                print "rules=" new_rules
            }
            in_general = 0
        }

        in_general {
            if ($0 ~ /^count=/) {
                if (!wrote_count) {
                    print "count=" new_count
                    wrote_count = 1
                }
                next
            }
            if ($0 ~ /^rules=/) {
                if (!wrote_rules) {
                    print "rules=" new_rules
                    wrote_rules = 1
                }
                next
            }
            print
            next
        }

        {
            print
        }

        END {
            if (in_general) {
                if (!wrote_count) {
                    print "count=" new_count
                }
                if (!wrote_rules) {
                    print "rules=" new_rules
                }
            }
        }
    ' "${file}" > "${tmp_file}"

    mv "${tmp_file}" "${file}"
}

append_rule_block() {
    local target_file="$1"
    local source_file="$2"
    local rule_id="$3"

    printf '\n' >> "${target_file}"
    awk -v rule_id="${rule_id}" '
        $0 == "[" rule_id "]" { in_rule = 1 }
        in_rule { print }
    ' "${source_file}" >> "${target_file}"
}

reload_kwin() {
    if command -v qdbus6 >/dev/null 2>&1; then
        qdbus6 org.kde.KWin /KWin reconfigure >/dev/null 2>&1 || true
        return
    fi
    if command -v qdbus >/dev/null 2>&1; then
        qdbus org.kde.KWin /KWin reconfigure >/dev/null 2>&1 || true
    fi
}

install_osk() {
    mkdir -p "${BIN_DIR}"
    install -m 755 "${OSK_SRC}" "${BIN_DIR}/osk.py"
}

install_desktop_entry() {
    local tmp_file

    mkdir -p "${APP_DIR}"
    tmp_file="$(mktemp)"
    sed "s|@OSK_BIN@|${BIN_DIR}/osk.py|g" "${DESKTOP_SRC}" > "${tmp_file}"
    install -m 644 "${tmp_file}" "${APP_DIR}/osk.desktop"
    rm -f "${tmp_file}"

    if command -v update-desktop-database >/dev/null 2>&1; then
        update-desktop-database "${APP_DIR}" >/dev/null 2>&1 || true
    fi
}

install_kwin_rule() {
    local source_rule_id source_description source_wmclass

    source_rule_id="$(extract_first_rule_id "${RULES_SRC}")"
    source_description="$(extract_key_from_section "${RULES_SRC}" "${source_rule_id}" "Description")"
    source_wmclass="$(extract_key_from_section "${RULES_SRC}" "${source_rule_id}" "wmclass")"

    if [[ -z "${source_rule_id}" || -z "${source_description}" || -z "${source_wmclass}" ]]; then
        echo "无法从 ${RULES_SRC} 提取 KWin 规则。" >&2
        exit 1
    fi

    mkdir -p "${CONFIG_DIR}"

    if [[ ! -f "${KWIN_RULES_FILE}" ]]; then
        install -m 644 "${RULES_SRC}" "${KWIN_RULES_FILE}"
        reload_kwin
        return
    fi

    if rule_section_exists "${KWIN_RULES_FILE}" "${source_rule_id}" || \
        rule_metadata_exists "${KWIN_RULES_FILE}" "${source_description}" "${source_wmclass}"; then
        reload_kwin
        return
    fi

    update_general_section "${KWIN_RULES_FILE}" "${source_rule_id}"
    append_rule_block "${KWIN_RULES_FILE}" "${RULES_SRC}" "${source_rule_id}"
    reload_kwin
}

main() {
    require_file "${OSK_SRC}"
    require_file "${DESKTOP_SRC}"
    require_file "${RULES_SRC}"

    install_osk
    install_desktop_entry
    install_kwin_rule

    cat <<EOF
安装完成：
- 脚本已复制到 ${BIN_DIR}/osk.py
- 桌面文件已复制到 ${APP_DIR}/osk.desktop
- KWin 规则已写入 ${KWIN_RULES_FILE}

如果当前会话里规则没有立即生效，请重新登录 KDE Plasma。
EOF
}

main "$@"
