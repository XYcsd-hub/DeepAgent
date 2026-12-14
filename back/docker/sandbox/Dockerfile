# 工作区沙箱镜像：Python 3.12 + 常用数据分析/绘图依赖。
# 基础镜像优先使用本地已有版本，避免 Docker Hub 拉取；依赖从 PyPI 安装。
FROM python:3.12.16-bookworm

ENV PIP_NO_CACHE_DIR=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN pip install --no-cache-dir \
    pandas \
    numpy \
    matplotlib \
    openpyxl
