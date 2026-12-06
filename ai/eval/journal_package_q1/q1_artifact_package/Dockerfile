FROM python:3.12-slim
WORKDIR /workspace/ai
RUN apt-get update && apt-get install -y --no-install-recommends curl git && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml ./
RUN pip install --no-cache-dir -e ".[dev]" matplotlib numpy
COPY . .
CMD ["pytest", "-q"]
