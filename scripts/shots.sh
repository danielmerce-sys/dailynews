mkdir -p shots; U=https://panel-leidas.danielmerce.workers.dev/
{ curl -s -w ' %{http_code}\n' $U
curl -s -w ' %{http_code}\n' -X POST -H 'Authorization: Bearer mala' -d '{"ops":[]}' $U
curl -s -i -X OPTIONS -H 'Origin: https://danielmerce-sys.github.io' -H 'Access-Control-Request-Method: POST' $U | grep -iE '^HTTP|access-control'; } > shots/log.txt
