# ============================================================
# Dockerfile - Build image cho Social Monitor
# ============================================================
#
# GIẢI THÍCH DOCKERFILE:
# Dockerfile = "công thức" để tạo Docker image
# Mỗi lệnh (FROM, RUN, COPY...) tạo 1 "layer"
# Layer được cache → build nhanh hơn lần sau
#
# MULTI-STAGE BUILD (đang dùng):
# Stage 1 (builder): Cài dependencies
# Stage 2 (final):   Chỉ copy những gì cần chạy
# → Image nhỏ hơn, bảo mật hơn
# ============================================================

# Stage 1: Base image với Python
FROM python:3.11-slim AS base

# Ngăn Python tạo file .pyc (tiết kiệm space)
ENV PYTHONDONTWRITEBYTECODE=1
# Tắt output buffering (log xuất hiện ngay lập tức)
ENV PYTHONUNBUFFERED=1

# Tạo thư mục làm việc
WORKDIR /app

# Cài system dependencies
RUN apt-get update && apt-get install -y \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# Copy và cài Python dependencies
# Copy requirements.txt trước → cache layer này
# Chỉ rebuild khi requirements.txt thay đổi
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy source code
COPY . .

# Tạo thư mục logs
RUN mkdir -p logs

# Expose port dashboard
EXPOSE 8000

# Command mặc định
CMD ["python", "run.py"]
