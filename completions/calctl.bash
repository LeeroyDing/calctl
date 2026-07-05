# bash completion for calctl
_calctl() {
    local cur prev commands
    COMPREPLY=()
    cur="${COMP_WORDS[COMP_CWORD]}"
    prev="${COMP_WORDS[COMP_CWORD-1]}"
    commands="today tomorrow upcoming week month agenda next now free search show calendars add edit move delete calendar-create calendar-rename calendar-delete export import open doctor onboard config"

    if [ "$COMP_CWORD" -eq 1 ]; then
        COMPREPLY=( $(compgen -W "$commands" -- "$cur") )
        return 0
    fi
    case "$prev" in
        --format) COMPREPLY=( $(compgen -W "human table" -- "$cur") ); return 0 ;;
        --repeat) COMPREPLY=( $(compgen -W "daily weekly biweekly monthly yearly" -- "$cur") ); return 0 ;;
    esac
    case "$cur" in
        -*) COMPREPLY=( $(compgen -W "--json --format --calendar --start --end --duration --all-day --location --notes --url --alarm --repeat --every --until --count --future --yes --days --next --help" -- "$cur") ); return 0 ;;
    esac
    if [ "${COMP_WORDS[1]}" = "import" ]; then
        COMPREPLY=( $(compgen -f -X '!*.ics' -- "$cur") $(compgen -d -- "$cur") )
    fi
    return 0
}
complete -F _calctl calctl
