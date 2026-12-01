FROM python:3.11-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PYTHONPATH=/work
WORKDIR /work
COPY services/eval-runner/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
COPY evalkit /work/evalkit
# 不设 ENTRYPOINT：每次 compose run 自行给出要执行的模块，避免参数被解释成脚本名
