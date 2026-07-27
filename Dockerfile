# Container for the ReplyQuill lead-magnet demo (lead-magnet/demo_app.py).
# Portable across managed hosts (Render, Fly.io, any container host): they inject a
# $PORT, and we bind 0.0.0.0 so the service is reachable. No secret is ever baked in.
FROM python:3.12-slim

WORKDIR /app

# Install the single dependency first, so a code-only change reuses this layer.
COPY lead-magnet/requirements.txt lead-magnet/requirements.txt
RUN pip install --no-cache-dir -r lead-magnet/requirements.txt

# Copy the whole repo — demo_core imports review-response-agent/reply.py by relative
# path, so the directory layout must be preserved.
COPY . .

# Turn on live drafting by default; demo_app only actually calls the LLM if
# ANTHROPIC_API_KEY is ALSO present (set it as a host secret), otherwise it serves the
# deterministic templated drafts. The key is never part of the image.
ENV REPLYQUILL_LIVE=1
EXPOSE 8790

# Shell form so ${PORT} (injected by the host) expands; falls back to 8790 locally.
CMD ["sh", "-c", "python lead-magnet/demo_app.py --serve --host 0.0.0.0 --port ${PORT:-8790}"]
