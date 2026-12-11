#!/usr/bin/env bash
set -euo pipefail

export LC_ALL=C
base_url=${BASE_URL:?Set BASE_URL to the service URL}
base_url=${base_url%/}
cost=${GENERATION_COST:?Set GENERATION_COST to the configured credit price}
# Settings also accepts signed, zero-padded and integral decimal strings.
cost=$(printf '%s' "$cost" | sed -E 's/^[[:space:]]*\+?//; s/[[:space:]]*$//; s/_//g; s/\.0+$//; s/^0+//')
max_price=9223372036854775807
# shellcheck disable=SC2071 # Compare decimal strings before signed arithmetic can overflow.
if [[ ! "$cost" =~ ^[1-9][0-9]{0,18}$ ]] || [[ ${#cost} == "${#max_price}" && "$cost" > "$max_price" ]]; then
    echo "Invalid GENERATION_COST" >&2
    exit 1
fi
max_topup=1000000
amount=$cost
(( cost <= max_topup )) || amount=$max_topup
# Larger fixtures can be supplied without issuing an unbounded number of payments.
funded_user=${SMOKE_FUNDED_USER_ID:-}
if [[ -z "$funded_user" ]] && (( cost > 100 * max_topup )); then
    echo "Set SMOKE_FUNDED_USER_ID to a dedicated account with $((cost - amount)) credits" >&2
    exit 2
fi
workdir=$(mktemp -d "${TMPDIR:-/tmp}/credits-smoke.XXXXXX")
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
    local expected=$2 path=$3
    local args=(--request GET)
    if [[ $# == 4 ]]; then
        args=(-H 'Content-Type: application/json' --data-binary "$4")
    fi
    local status
    status=$(curl -sS --max-time 15 -D "$headers" -o "$body" -w '%{http_code}' \
        "${args[@]}" "$base_url/v1$path") || fail "HTTP request failed"
    [[ "$status" == "$expected" ]] || fail "expected HTTP $expected, got $status"
}

body_matches() {
    grep -Eq "$1" "$body" || fail "$2"
}

replayed() {
    grep -Eiq '^Idempotent-Replayed:[[:space:]]*true[[:space:]]*$' "$headers" \
        || fail "missing replay header"
}

problem() {
    grep -Eiq '^Content-Type:[[:space:]]*application/problem\+json[[:space:]]*$' "$headers" \
        || fail "incorrect problem content type"
    body_matches "\"code\"[[:space:]]*:[[:space:]]*\"$1\"" "expected error $1"
}

deadline=$((SECONDS + 60))
ready=false
while (( SECONDS < deadline )); do
    remaining=$((deadline - SECONDS))
    (( remaining > 2 )) && remaining=2
    if (( remaining > 0 )) && [[ $(curl -s --max-time "$remaining" -o "$body" -w '%{http_code}' \
        "$base_url/health/ready") == 200 ]]; then
        ready=true
        break
    fi
    (( SECONDS >= deadline )) || sleep 1
done
[[ "$ready" == true ]] || fail "service did not become ready within 60 seconds"
body_matches '"status"[[:space:]]*:[[:space:]]*"ok"' "unexpected readiness response"
pass

nonce=$(od -An -N16 -tx1 /dev/urandom | tr -d '[:space:]')
user_id=$((16#${nonce:0:15} + 1))
initial=$((cost - amount))
if [[ -n "$funded_user" ]]; then
    [[ "$funded_user" =~ ^[1-9][0-9]*$ ]] || fail "invalid SMOKE_FUNDED_USER_ID"
    user_id=$funded_user
    request "verify starting balance of dedicated smoke account" 200 "/balance?user_id=$user_id&limit=1"
    body_matches "\"balance\"[[:space:]]*:[[:space:]]*${initial}[[:space:]]*[,}]" "incorrect starting balance"
else
    remaining=$initial
    while (( remaining > 0 )); do
        chunk=$max_topup
        (( chunk <= remaining )) || chunk=$remaining
        request "prepare generation credits" 200 "/topup" \
            "{\"user_id\":$user_id,\"payment_id\":\"seed-$nonce-$remaining\",\"amount\":$chunk}"
        remaining=$((remaining - chunk))
    done
fi
payment_id="smoke-$nonce"
missing_id="${nonce:0:8}-${nonce:8:4}-4${nonce:13:3}-8${nonce:17:3}-${nonce:20:12}"
payment="{\"user_id\":$user_id,\"payment_id\":\"$payment_id\",\"amount\":$amount}"
create="{\"user_id\":$user_id}"

request "top up $amount credits" 200 "/topup" "$payment"
body_matches "\"balance_after\"[[:space:]]*:[[:space:]]*${cost}[[:space:]]*[,}]" "unexpected balance"
cp "$body" "$workdir/first-topup"
pass

request "replay payment" 200 "/topup" "$payment"
replayed
cmp -s "$body" "$workdir/first-topup" || fail "payment replay changed the body"
pass

request "reject conflicting payment" 409 "/topup" \
    "{\"user_id\":$user_id,\"payment_id\":\"$payment_id\",\"amount\":$((amount == 1 ? 2 : 1))}"
problem PAYMENT_ID_CONFLICT
pass

request "create generation" 201 "/generations" "$create"
body_matches '"status"[[:space:]]*:[[:space:]]*"pending"' "generation is not pending"
id=$(sed -nE 's/.*"id"[[:space:]]*:[[:space:]]*"([[:xdigit:]]{8}-[[:xdigit:]]{4}-[[:xdigit:]]{4}-[[:xdigit:]]{4}-[[:xdigit:]]{12})".*/\1/p' "$body")
[[ -n "$id" ]] || fail "missing generation UUID"
complete="/generations/$id/complete"
pass

request "reject insufficient balance" 402 "/generations" "$create"
problem INSUFFICIENT_CREDITS
pass

request "complete with a refund" 200 "$complete" '{"ok":false}'
body_matches '"status"[[:space:]]*:[[:space:]]*"failed"' "generation is not failed"
cp "$body" "$workdir/first-completion"
pass

request "replay completion" 200 "$complete" '{"ok":false}'
replayed
cmp -s "$body" "$workdir/first-completion" || fail "completion replay changed the body"
pass

request "reject conflicting completion" 409 "$complete" '{"ok":true}'
problem GENERATION_ALREADY_COMPLETED
pass

request "reject unknown generation" 404 "/generations/$missing_id/complete" '{"ok":true}'
problem GENERATION_NOT_FOUND
pass

request "verify final balance and ledger" 200 "/balance?user_id=$user_id&limit=3"
body_matches "\"balance\"[[:space:]]*:[[:space:]]*${cost}[[:space:]]*[,}]" "expected a balance of $cost"
awk -v cost="$cost" -v amount="$amount" -v id="$id" -v payment="$payment_id" '
    BEGIN { RS="[{}]" }
    /"kind"/ {
        gsub(/[[:space:]]/, "")
        count++
        if (index($0, "\"kind\":\"refund\"") && $0 ~ ("\"amount\":" cost "(,|$)") && index($0, id)) refunds++
        if (index($0, "\"kind\":\"charge\"") && $0 ~ ("\"amount\":-" cost "(,|$)") && index($0, id)) charges++
        if (index($0, "\"kind\":\"topup\"") && $0 ~ ("\"amount\":" amount "(,|$)") && index($0, payment)) topups++
    }
    END { exit !(count == 3 && refunds == 1 && charges == 1 && topups == 1) }
' "$body" || fail "unexpected ledger operations"
pass
