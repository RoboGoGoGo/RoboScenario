# Shared by the Isaac and browser launchers. Caller runs in the checkout root.
# Print the full ID of a running container, or wait for --rm to release its name.
managed_container() {
    local name=$1 action=$2 row id state owner original='' deadline=$((SECONDS + 60))
    local cleanup_after=$((SECONDS + 2))
    while :; do
        row=$(docker ps -a --no-trunc --filter "name=^/${name}$" \
            --format '{{.ID}} {{.State}} {{.Label "roboscenario.root"}}') || return 1
        [[ -n "$row" ]] || return 0
        read -r id state owner <<<"$row"
        if [[ "$owner" != "$PWD" || ( -n "$original" && "$id" != "$original" ) ]]; then
            echo "Refusing to modify $name. Its owner or container ID differs." >&2
            return 1
        fi
        if ((SECONDS >= deadline)); then
            echo "Docker still holds $name ($id, $state). Check docker inspect $id." >&2
            return 1
        fi
        case "$state" in
            running|paused|restarting)
                if [[ "$action" != stop ]]; then
                    printf '%s\n' "$id"
                    return 0
                fi
                if [[ -z "$original" ]]; then
                    docker stop "$id" >&2 || return 1
                    cleanup_after=$((SECONDS + 2))
                fi ;;
            removing) ;; # Docker is still releasing the old name.
            exited|dead)
                if ((SECONDS >= cleanup_after)); then
                    # Never force removal. Automatic deletion may win this race.
                    docker rm "$id" >/dev/null 2>&1 || true
                    cleanup_after=$((SECONDS + 2))
                fi ;;
            *)
                echo "Unexpected state $state for $name. Check docker inspect $id." >&2
                return 1 ;;
        esac
        original=$id
        sleep 0.2
    done
}
