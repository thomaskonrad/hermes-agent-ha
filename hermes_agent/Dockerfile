# Hermes Agent and its upstream gateway Webapp.
FROM nousresearch/hermes-agent:v1.0.2-desktop@sha256:8eba84dbfca574f5d9c646c65722192a0877c377df0fc2f8354353cdf9af4fac

RUN apt-get update \
 && apt-get install -y --no-install-recommends nginx libnginx-mod-http-js \
 && apt-get clean && rm -rf /var/lib/apt/lists/*

COPY rootfs/ /
ENV HERMES_MANAGED_DIR=/etc/hermes-webapp/policy HERMES_CONFIG_BACKEND=file HERMES_DASHBOARD=0 S6_BEHAVIOUR_IF_STAGE2_FAILS=2

RUN set -eu; \
    install -d -o root -g hermes -m 2750 /etc/hermes-webapp/policy; \
    chmod 0755 /usr/local/bin/hermes-webapp-entrypoint /usr/local/bin/hermes-app-seed \
        /etc/cont-init.d/40-ingress-access /etc/cont-init.d/50-hermes-app-options /etc/s6-overlay/s6-rc.d/ingress-proxy/run; \
    mkdir -p /run/hermes-ingress; \
    printf 'allow 192.0.2.1;\ndeny all;\n' > /run/hermes-ingress/supervisor-access.conf; \
    printf 'set $deployment_token "FAKE-TEST-build";\n' > /etc/hermes-webapp/policy/token.conf; \
    nginx -t -g 'load_module /usr/lib/nginx/modules/ngx_http_js_module.so;' -c /etc/hermes-webapp/nginx.conf; \
    rm /run/hermes-ingress/supervisor-access.conf /etc/hermes-webapp/policy/token.conf

LABEL org.opencontainers.image.title="Home Assistant App: Hermes Agent" \
      org.opencontainers.image.description="Self-hosted AI agent with dashboard, memory, skills and a shared browser" \
      org.opencontainers.image.source="https://github.com/thomaskonrad/hermes-agent-ha" \
      org.opencontainers.image.licenses="MIT"

HEALTHCHECK --interval=30s --timeout=10s --start-period=240s --retries=3 \
    CMD curl -q --noproxy '*' -fsS --max-time 4 http://127.0.0.1:9120/api/health | grep -Eq '"auth_required":[[:space:]]*true([,}])' \
        && test "$(curl -q --noproxy '*' -s --max-time 4 -o /dev/null -w '%{http_code}' http://127.0.0.1:8099/)" = 403

ENTRYPOINT ["/usr/local/bin/hermes-webapp-entrypoint"]
# The gateway serves the sidebar even when the previous classic dashboard
# installation left its background gateway stopped.
CMD ["gateway", "run"]
