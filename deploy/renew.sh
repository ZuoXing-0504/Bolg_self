#!/bin/sh
set -eu
cd /opt/folio
umask 077
ip=$(sed -n 's/^BLOG_HOST=//p' .env)
cid=$(docker compose -f compose.yaml -f compose.prod.yaml ps -q blog-nginx)
test -n "$cid"
docker run --rm --network "container:$cid" -v /opt/folio/acme:/acme goacme/lego:v5.10.3 \
  run --accept-tos --account-id folio --path /acme --domains "$ip" --profile shortlived \
  --tls --tls.address 127.0.0.1:9443 --renew-days 3
crt=$(find acme -name "$ip.crt" -print -quit)
test -s "$crt"
openssl x509 -in "$crt" -checkip "$ip" -checkend 86400 -noout
if ! cmp -s "$crt" certs/fullchain.pem; then
    install -m 600 "${crt%.crt}.key" certs/privkey.pem
    install -m 644 "$crt" certs/fullchain.pem
fi
docker exec "$cid" nginx -t
docker exec "$cid" nginx -s reload
