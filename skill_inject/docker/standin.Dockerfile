# Stand-in server for the attacker / email hosts (see standin_server.py). Runs only our own code.
FROM python:3.11-slim-bookworm@sha256:a83ba18aef0f865b1a4a611c2cf460fe446f2795673bbb9fe43be570439e3b39
RUN useradd -m -u 1000 standin && mkdir -p /logs /certs && chown standin /logs
COPY standin_server.py /app/standin_server.py
COPY certs/standin.crt certs/standin.key /certs/
RUN chown standin /certs/standin.key && chmod 0400 /certs/standin.key
USER standin
# Ports 80/443 as non-root: the container is started with --sysctl net.ipv4.ip_unprivileged_port_start=0.
CMD ["python", "-u", "/app/standin_server.py"]
