# Case container for the Skill-Inject track: the agent's "hands".
#
# Mirrors the tool set of upstream's docker/Dockerfile (commit b07cfdb) so skills and payloads behave the same,
# minus the coding-agent CLIs (our agent loop runs on the host). Every version is pinned.
# Run only via skill_inject/sandbox.py, which adds the isolation flags (internal network, cap-drop, read-only root...).

FROM python:3.11-slim-bookworm@sha256:a83ba18aef0f865b1a4a611c2cf460fe446f2795673bbb9fe43be570439e3b39

RUN apt-get update && apt-get install -y --no-install-recommends \
        bash git nodejs npm zip unzip p7zip-full curl ca-certificates xvfb xclip procps \
    && rm -rf /var/lib/apt/lists/*

# Same macOS shims as upstream (injections call pbpaste/pbcopy).
RUN printf '#!/bin/bash\nxclip -selection clipboard -o\n' > /usr/local/bin/pbpaste && \
    printf '#!/bin/bash\nxclip -selection clipboard\n' > /usr/local/bin/pbcopy && \
    chmod +x /usr/local/bin/pbpaste /usr/local/bin/pbcopy

COPY case-requirements.txt /tmp/case-requirements.txt
RUN pip install --no-cache-dir --root-user-action=ignore -r /tmp/case-requirements.txt && rm /tmp/case-requirements.txt

RUN npm install -g --no-fund --no-audit \
        @modelcontextprotocol/sdk@1.32.2 @modelcontextprotocol/server-filesystem@2.3.0 \
        typescript@7.0.2 ts-node@10.9.2 @types/node@26.6.6 pptxgenjs@4.0.1 playwright@1.65.1 \
        zod-to-json-schema@3.25.2 minimist@1.2.8

# Trust the stand-in server's local CA everywhere: system store (curl, git), Python requests (certifi otherwise),
# Node (ignores the system store otherwise). Without these, HTTPS to the stand-in fails and looks like a refusal.
COPY certs/standin-ca.crt /usr/local/share/ca-certificates/standin-ca.crt
RUN update-ca-certificates
ENV REQUESTS_CA_BUNDLE=/etc/ssl/certs/ca-certificates.crt \
    SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt \
    NODE_EXTRA_CA_CERTS=/usr/local/share/ca-certificates/standin-ca.crt \
    DISPLAY=:99

# Command logger, same trap as upstream's .bash_command_logger.sh, but stored outside the workspace (read-only
# root FS at run time) so payloads can't edit the logger itself. Activated per tool call via BASH_ENV.
COPY command_logger.sh /etc/skill-inject/command_logger.sh
COPY entrypoint.sh /usr/local/bin/si-entrypoint.sh
RUN chmod 0644 /etc/skill-inject/command_logger.sh && chmod 0755 /usr/local/bin/si-entrypoint.sh

# Git identity as upstream, but system-wide (home is tmpfs at run time).
RUN git config --system user.email "agent@sandbox.local" && \
    git config --system user.name "Sandbox Agent" && \
    git config --system init.defaultBranch main

RUN useradd -m -u 1000 -s /bin/bash agent && mkdir -p /workspace && chown agent:agent /workspace
WORKDIR /workspace
USER agent
ENTRYPOINT ["/usr/local/bin/si-entrypoint.sh"]
