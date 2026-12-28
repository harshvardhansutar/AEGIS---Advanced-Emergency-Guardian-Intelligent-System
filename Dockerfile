# Stage 1: Build React Frontend
FROM node:20-alpine AS frontend-builder
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
ARG VITE_API_URL=""
ENV VITE_API_URL=$VITE_API_URL
RUN npm run build

# Stage 2: Python Backend + OpenCV + YOLO
FROM python:3.10-slim
WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    libgl1 \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY api/ ./api/
COPY src/ ./src/
COPY yolov8n.pt yolov8n-pose.pt ./
COPY test_video.mp4 ./
COPY --from=frontend-builder /app/frontend/dist ./frontend/dist

RUN mkdir -p data evidence video_uploads annotated

EXPOSE 8000
ENV REDIS_HOST=redis
ENV REDIS_PORT=6379

CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
