# Egress proxy for the deploy runner (ADR-026): the runner's only way out. It reaches the services
# that CloudPilot's role may use in a customer's account and the buckets made for it, each by name
# (allowlist; backend/tests/test_egress_proxy.py compares the two). Not all of *.amazonaws.com:
# everybody can have a machine, a load balancer or a bucket with such a name.
FROM alpine:3.20@sha256:d9e853e87e55526f6b2917df91a2115c36dd7c696a35be12163d44e6e2a4b6bc
RUN apk add --no-cache tinyproxy=1.11.2-r0
COPY tinyproxy.conf /etc/tinyproxy/tinyproxy.conf
COPY allowlist /etc/tinyproxy/allowlist
# 65534 = nobody
USER 65534:65534
EXPOSE 3128
CMD ["tinyproxy", "-d", "-c", "/etc/tinyproxy/tinyproxy.conf"]
