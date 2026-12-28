#!/bin/sh
set -eu
cd /opt/folio
umask 077
exec 9>/run/lock/folio-renew.lock
flock -w 120 9
ip=$(sed -n 's/^BLOG_HOST=//p' .env)
cid=$(docker compose -f compose.yaml -f compose.prod.yaml ps -q blog-nginx)
test -n "$cid"

# Keep the IP and DNS certificates separate. A failed order must not block the other one.
install_pair() {
    src=$1
    dest=$2
    key=$3
    openssl x509 -in "$src" -checkend 86400 -noout || return 1
    openssl x509 -in "$src" -pubkey -noout > "$tmp/pub" || return 1
    openssl pkey -in "${src%.crt}.key" -pubout > "$tmp/keypub" || return 1
    cmp -s "$tmp/pub" "$tmp/keypub" || return 1
    if ! cmp -s "$src" "$dest" || ! cmp -s "${src%.crt}.key" "$key"; then
        install -m 600 "${src%.crt}.key" "$key.new" || return 1
        install -m 644 "$src" "$dest.new" || return 1
        mv "$key.new" "$key" || return 1
        mv "$dest.new" "$dest" || return 1
    fi
}
tmp=$(mktemp -d)
trap 'rm -f "$tmp/pub" "$tmp/keypub"; rmdir "$tmp"' EXIT

renew_ip() {
    docker run --rm --network "container:$cid" -v /opt/folio/acme:/acme goacme/lego:v5.10.3 \
        run --accept-tos --account-id folio --path /acme --domains "$ip" --profile shortlived \
        --tls --tls.address 127.0.0.1:9443 --renew-days 3 || return 1
    crt="acme/certificates/$ip.crt"
    openssl x509 -in "$crt" -checkip "$ip" -noout | grep -q 'does match' || return 1
    install_pair "$crt" certs/fullchain.pem certs/privkey.pem
}

renew_domain() {
    docker run --rm --network "container:$cid" -v /opt/folio/acme:/acme goacme/lego:v5.10.3 \
        run --account-id folio --path /acme --domains yunpanyu.art --domains www.yunpanyu.art \
        --tls --tls.address 127.0.0.1:9443 --renew-days 20 || return 1
    crt=acme/certificates/yunpanyu.art.crt
    for host in yunpanyu.art www.yunpanyu.art; do
        openssl x509 -in "$crt" -checkhost "$host" -noout | grep -q 'does match' || return 1
    done
    install_pair "$crt" certs/yunpanyu.art.crt certs/yunpanyu.art.key || return 1
    install -m 644 deploy/nginx/yunpanyu.conf certs/domain-yunpanyu.conf.new || return 1
    mv certs/domain-yunpanyu.conf.new certs/domain-yunpanyu.conf
}

rc=0
case "${1:-all}" in
    domain) renew_domain || rc=1 ;;
    all)
        renew_ip || rc=1
        if [ -f certs/domain-yunpanyu.conf ]; then
            renew_domain || rc=1
        fi
        ;;
    *) exit 2 ;;
esac
docker exec "$cid" nginx -t
docker exec "$cid" nginx -s reload
exit "$rc"
