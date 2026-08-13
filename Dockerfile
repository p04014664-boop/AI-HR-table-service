FROM python:3.11-slim

WORKDIR /app
ARG APP_VERSION=0.1.0
ARG GIT_COMMIT=unknown
ARG BUILD_TIME=unknown
ENV APP_VERSION=${APP_VERSION} \
    GIT_COMMIT=${GIT_COMMIT} \
    BUILD_TIME=${BUILD_TIME}
COPY requirements.txt .
RUN pip install --no-cache-dir -i https://pypi.tuna.tsinghua.edu.cn/simple -r requirements.txt

COPY *.py ./
RUN mkdir -p data

# 密钥不进镜像，运行时用 --env-file .env 传入
CMD ["python", "main.py"]
