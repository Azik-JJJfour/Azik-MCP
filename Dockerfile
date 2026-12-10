FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /srv
RUN pip install --no-cache-dir uv
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY app app
# 관리자(root)가 아닌 계정으로 실행한다
USER 10001
ENV HOST=0.0.0.0 PORT=8001
CMD [".venv/bin/python", "-m", "app.server"]
