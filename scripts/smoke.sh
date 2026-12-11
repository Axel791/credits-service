#!/usr/bin/env bash
# End-to-end check of a running service over HTTP: top-up, replay, generation, refund.
set -euo pipefail

base_url=${BASE_URL:?Set BASE_URL to the service URL}
base_url=${base_url%/}
cost=${GENERATION_COST:-10}
# One top-up of at most 1 000 000 credits pays for one generation.
if [[ ! "$cost" =~ ^[1-9][0-9]{0,6}$ ]] || (( cost > 1000000 )); then
    echo "Smoke needs GENERATION_COST from 1 to 1000000" >&2
    exit 1
fi

workdir=$(mktemp -d)
trap 'rm -rf "$workdir"' EXIT
body=$workdir/body
headers=$workdir/headers
step="readiness"

fail() {
    printf 'FAIL %s (%s)\n' "$step" "$1" >&2
    if [[ -s "$body" ]]; then
        cat "$body" >&2
        printf '\n' >&2
    fi
    exit 1
}

pass() {
    printf 'PASS %s\n' "$step"
}

request() {
    step=$1
    local expected=$2 path=$3 args=(--request GET)
    if [[ $# == 4 ]]; then
        args=(-H 'Content-Type: application/json' --data-binary "$4")
    fi
    local status
    status=$(curl -sS --max-time 15 -D "$headers" -o "$body" -w '%{http_code}' \
        "${args[@]}" "$base_url/v1$path") || fail "HTTP request failed"
    [[ "$status" == "$expected" ]] || fail "expected HTTP $expected, got $status"
}

body_has() {
    grep -Eq "$1" "$body" || fail "$2"
}

replayed() {
    grep -Eiq '^Idempotent-Replayed:[[:space:]]*true' "$headers" || fail "missing replay header"
}

problem() {
    grep -Eiq '^Content-Type:[[:space:]]*application/problem\+json' "$headers" \
        || fail "incorrect problem content type"
    body_has "\"code\":\"$1\"" "expected error $1"
}

for _ in $(seq 60); do
    curl -fsS --max-time 2 -o "$body" "$base_url/health/ready" 2>/dev/null && break
    sleep 1
done
body_has '"status":"ok"' "service did not become ready within 60 seconds"
pass

nonce=$(od -An -N8 -tx1 /dev/urandom | tr -d '[:space:]')
user_id=$((16#${nonce:0:12} + 1))
payment="{\"user_id\":$user_id,\"payment_id\":\"smoke-$nonce\",\"amount\":$cost}"
create="{\"user_id\":$user_id}"
complete="/generations/{id}/complete"

request "top up $cost credits" 200 "/topup" "$payment"
body_has "\"balance_after\":${cost}[,}]" "unexpected balance"
cp "$body" "$workdir/topup"
pass

request "replay payment" 200 "/topup" "$payment"
replayed
cmp -s "$body" "$workdir/topup" || fail "payment replay changed the body"
pass

request "reject conflicting payment" 409 "/topup" \
    "{\"user_id\":$((user_id + 1)),\"payment_id\":\"smoke-$nonce\",\"amount\":$cost}"
problem PAYMENT_ID_CONFLICT
pass

request "create generation" 201 "/generations" "$create"
body_has '"status":"pending"' "generation is not pending"
id=$(sed -nE 's/.*"id":"([0-9a-f-]{36})".*/\1/p' "$body")
[[ -n "$id" ]] || fail "missing generation UUID"
complete=${complete/\{id\}/$id}
pass

request "reject insufficient balance" 402 "/generations" "$create"
problem INSUFFICIENT_CREDITS
pass

request "complete with a refund" 200 "$complete" '{"ok":false}'
body_has '"status":"failed"' "generation is not failed"
cp "$body" "$workdir/completion"
pass

request "replay completion" 200 "$complete" '{"ok":false}'
replayed
cmp -s "$body" "$workdir/completion" || fail "completion replay changed the body"
pass

request "reject conflicting completion" 409 "$complete" '{"ok":true}'
problem GENERATION_ALREADY_COMPLETED
pass

request "reject unknown generation" 404 \
    "/generations/00000000-0000-4000-8000-000000000000/complete" '{"ok":true}'
problem GENERATION_NOT_FOUND
pass

request "verify final balance and ledger" 200 "/balance?user_id=$user_id"
body_has "\"balance\":$cost," "expected a balance of $cost"
for kind in refund charge topup; do
    body_has "\"kind\":\"$kind\"" "missing $kind operation"
done
pass
