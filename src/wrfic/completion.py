"""`wrfic completion`: Tab completion for bash.

`wrfic completion --install` saves the script where Ubuntu's bash looks for user completions
(~/.local/share/bash-completion/completions/wrfic). A new terminal then completes wrfic commands,
options and values when you press Tab. The .deb package installs the same script for everyone.
"""
from __future__ import annotations

import os
from pathlib import Path

BASH_SCRIPT = r'''# bash completion for wrfic (https://github.com/ArnobSen85/wrfic)

_wrfic_recent_runs() {
    # the 8 most recent GFS runs (00, 06, 12, 18 UTC) that have had about 4 hours to appear
    local now base i
    now=$(date -u +%s)
    base=$(( (now - 4 * 3600) / 21600 * 21600 ))
    for ((i = 0; i < 8; i++)); do
        date -u -d "@$((base - i * 21600))" +%Y%m%d%H
    done
}

_wrfic_unused() {
    # print the options in $1 that are not already typed on the command line,
    # treating --hours/--end and --dry-run/--urls-only as pairs where only one can be used
    local opts="$1" used="" w o out=""
    for w in "${COMP_WORDS[@]:1:COMP_CWORD-1}"; do
        case "$w" in
            --hours | --end)        used+=" --hours --end" ;;
            --dry-run | --urls-only) used+=" --dry-run --urls-only" ;;
            --install | --uninstall) used+=" --install --uninstall" ;;
            --*)                    used+=" $w" ;;
        esac
    done
    for o in $opts; do
        [[ " $used " == *" $o "* ]] || out+="$o "
    done
    echo "$out"
}

_wrfic() {
    local cur prev cmd i
    COMPREPLY=()
    cur="${COMP_WORDS[COMP_CWORD]}"
    prev="${COMP_WORDS[COMP_CWORD - 1]}"

    cmd=""
    for ((i = 1; i < COMP_CWORD; i++)); do
        case "${COMP_WORDS[i]}" in
            get | verify | completion) cmd="${COMP_WORDS[i]}"; break ;;
        esac
    done

    case "$cmd" in
        "")
            COMPREPLY=($(compgen -W "get verify completion --help --version" -- "$cur"))
            ;;
        get)
            case "$prev" in
                --init)    COMPREPLY=($(compgen -W "$(_wrfic_recent_runs)" -- "$cur")); return ;;
                --step)    COMPREPLY=($(compgen -W "3 6" -- "$cur")); return ;;
                --source)  COMPREPLY=($(compgen -W "auto aws gdex nomads" -- "$cur")); return ;;
                --workers) COMPREPLY=($(compgen -W "1 2 3 4 5 6 7 8" -- "$cur")); return ;;
                --out)     compopt -o filenames 2>/dev/null; COMPREPLY=($(compgen -d -- "$cur")); return ;;
                --hours | --end) return ;;
            esac
            COMPREPLY=($(compgen -W "$(_wrfic_unused "--init --hours --end --step --out --source --workers --dry-run --urls-only --help")" -- "$cur"))
            ;;
        verify)
            if [[ "$cur" == -* ]]; then
                COMPREPLY=($(compgen -W "$(_wrfic_unused "--offline --help")" -- "$cur"))
            else
                compopt -o filenames 2>/dev/null
                COMPREPLY=($(compgen -d -- "$cur"))
            fi
            ;;
        completion)
            COMPREPLY=($(compgen -W "$(_wrfic_unused "bash --install --uninstall --help")" -- "$cur"))
            ;;
    esac
}

complete -F _wrfic wrfic
'''


def user_script_path() -> Path:
    data = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return Path(data) / "bash-completion" / "completions" / "wrfic"


def run(args) -> int:
    path = user_script_path()
    if args.install:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(BASH_SCRIPT)
        print(f"Tab completion installed: {path}")
        print("Open a new terminal, then type `wrfic ` and press Tab twice.")
        return 0
    if args.uninstall:
        if path.exists():
            path.unlink()
            print(f"Tab completion removed: {path}")
        else:
            print("Tab completion was not installed for your user; nothing to remove.")
        return 0
    print(BASH_SCRIPT, end="")
    return 0
