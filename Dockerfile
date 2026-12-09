FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src

# Systeembibliotheken voor OpenCV en PaddlePaddle
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# CPU-versie van PyTorch (veel kleiner dan de CUDA-versie). Trainen doe je op
# een GPU buiten Docker of in Google Colab; zie README.
COPY requirements.txt .
RUN pip install --no-cache-dir torch torchvision --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir -r requirements.txt

COPY src/ src/
COPY website/ website/
COPY tests/ tests/
COPY pytest.ini train.py evaluate.py ./

CMD ["python", "-m", "kenteken.herken", "--help"]
