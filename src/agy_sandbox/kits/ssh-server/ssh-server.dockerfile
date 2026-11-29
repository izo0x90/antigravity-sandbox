# syntax=docker/dockerfile:1
# Overlay: the server's start script under the agent's home. Staged under /out and chowned
# there so /home itself stays root-owned (an overlay's directory entries override the
# base's, owner included). The sshd binary itself is the workload image's (openssh-server).
ARG BASE_IMAGE=docker.io/sbx/shell-image:latest
FROM ${BASE_IMAGE} AS build
USER root
COPY ssh_server.sh /tmp/ssh_server.sh
RUN set -eu; \
    mkdir -p /out/home/agent/.local/share/agy-sandbox; \
    install -m 0644 /tmp/ssh_server.sh /out/home/agent/.local/share/agy-sandbox/ssh_server.sh; \
    chown -R 1000:1000 /out/home/agent

FROM scratch
COPY --from=build /out /
