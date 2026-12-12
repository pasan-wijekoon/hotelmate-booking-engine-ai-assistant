# this is about squid proxy

docker run --r -p 127.0.0.1:3128:3128 -v "${PWD}/proxy/squid.conf:/etc/squid/squid.conf" ubuntu/squid