FROM python:3.12-slim

WORKDIR /workspace/ai

RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin app

COPY pyproject.toml ./
RUN pip install --no-cache-dir -e ".[dev]"

COPY . .
USER 10001

CMD ["pytest", "-q"]
