FROM python:3.11-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    YOLO_CONFIG_DIR=/tmp/ultralytics \
    MPLCONFIGDIR=/tmp/matplotlib \
    OMP_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1 \
    MKL_NUM_THREADS=1 \
    INTERSECTION_DB=/tmp/traffic/runs.sqlite3

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates curl libgl1 libglib2.0-0 libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt requirements-video.txt ./
RUN python -m pip install torch==2.7.1 torchvision==0.22.1 --index-url https://download.pytorch.org/whl/cpu \
    && python -m pip install -r requirements-video.txt "ultralytics==8.4.218" "torch==2.7.1+cpu" "torchvision==0.22.1+cpu"

RUN curl -fL --retry 5 -o yolo11n.pt https://github.com/ultralytics/assets/releases/download/v8.3.0/yolo11n.pt

COPY app.py ./
COPY intersection ./intersection
COPY data ./data
COPY Video ./Video
COPY Tainan_Long_*.mp4 ./

EXPOSE 10000
CMD ["sh", "-c", "exec python -m streamlit run app.py --server.address=0.0.0.0 --server.port=${PORT:-10000} --server.headless=true --browser.gatherUsageStats=false"]
