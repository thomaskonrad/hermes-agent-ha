# Side-by-side Webapp experiment only. Keep the upstream code and supervision tree.
FROM nousresearch/hermes-agent:v1.0.1-desktop@sha256:6744ddda9e8feb07ec6306b0ed74eb676c04a159b5a897cb822c5c3f430e1944

RUN apt-get update \
 && apt-get install -y --no-install-recommends nginx libnginx-mod-http-js \
 && apt-get clean && rm -rf /var/lib/apt/lists/*

COPY rootfs/ /
ENV HERMES_MANAGED_DIR=/etc/hermes-webapp/policy HERMES_CONFIG_BACKEND=file HERMES_DASHBOARD=0

RUN set -eu; \
    install -d -o root -g hermes -m 2750 /etc/hermes-webapp/policy; \
    chmod 0755 /usr/local/bin/hermes-delegation-pending /usr/local/bin/hermes-webapp-test-entrypoint /etc/cont-init.d/01-webapp-test-start \
        /etc/s6-overlay/s6-rc.d/ingress-proxy/run; \
    mkdir -p /run/hermes-ingress; \
    printf 'allow 192.0.2.1;\ndeny all;\ninclude /etc/hermes-webapp/owner-gate.nginx;\n' > /run/hermes-ingress/supervisor-access.conf; \
    touch /run/hermes-ingress/webapp-origins.map; \
    nginx -t -g 'load_module /usr/lib/nginx/modules/ngx_http_js_module.so;' -c /etc/hermes-webapp/nginx.conf; \
    rm -f /run/hermes-ingress/supervisor-access.conf /run/hermes-ingress/webapp-origins.map

# A successful health response from a private-launch listener is NOT healthy.
HEALTHCHECK --interval=30s --timeout=10s --start-period=240s --retries=3 \
    CMD if [ ! -e /etc/hermes-webapp/policy/webapp-origins.map ]; then \
            /usr/bin/curl -q --noproxy '*' -sSI --max-time 4 http://127.0.0.1:8099/ | /usr/bin/grep -Fq 'X-Hermes-State: delegation-pending' \
            && test "$(/usr/bin/curl -q --noproxy '*' -s --max-time 2 -o /dev/null -w '%{http_code}' http://127.0.0.1:9120/api/health)" = 000; \
        else /usr/bin/curl -q --noproxy '*' -fsS --max-time 4 http://127.0.0.1:9120/api/health | /usr/bin/grep -Eq '"auth_required":[[:space:]]*true([,}])'; fi \
        && test "$(/usr/bin/curl -q --noproxy '*' -s --max-time 4 -o /dev/null -w '%{http_code}' http://127.0.0.1:8099/)" = 403

ENTRYPOINT ["/usr/local/bin/hermes-webapp-test-entrypoint"]
CMD ["sleep", "infinity"]
