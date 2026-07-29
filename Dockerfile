# backtest-reality-check — MCP server over stdio.
#
# Pure standard library: there is no requirements.txt and no build step, so this
# image is just Python plus two source files. Nothing is fetched at runtime —
# the server takes no market data, no API keys and makes no outbound calls, so
# it works fine with the network disabled.
#
#   docker build -t backtest-reality-check .
#   docker run --rm -i backtest-reality-check
#
# It speaks JSON-RPC on stdin/stdout, so -i is required and -t must NOT be used.

FROM python:3.12-slim

# Unbuffered stdout matters for a stdio transport: without it, responses can sit
# in the buffer and an introspection probe times out waiting for a reply it has
# already been sent.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

COPY src/ ./src/
COPY tests/ ./tests/

# Fail the build rather than ship a server whose maths has drifted. Every anchor
# is a published value, including one asserting the tool's own blind spot.
RUN python3 tests/test_anchors.py

# Run as a non-root user — the process needs no filesystem or network access.
RUN useradd --create-home --uid 10001 mcp
USER mcp

ENTRYPOINT ["python3", "/app/src/server.py"]
