FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    GSI_HOST=0.0.0.0 \
    GSI_NO_BROWSER=1 \
    GSI_DEVICE=cpu \
    GSI_PORT=8765 \
    HF_HOME=/app/.models/huggingface

WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 gsi \
    && useradd --create-home --uid 10001 --gid gsi gsi \
    && install -d -o gsi -g gsi /app/data /app/.models

RUN python -m pip install --no-cache-dir "torch==2.9.1" \
    --index-url https://download.pytorch.org/whl/cpu

COPY requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt && python -m pip check

COPY gsi ./gsi
COPY static ./static
COPY docs ./docs
COPY run_mcp.py ./

USER gsi
EXPOSE 8765
CMD ["python", "-m", "gsi.web"]
