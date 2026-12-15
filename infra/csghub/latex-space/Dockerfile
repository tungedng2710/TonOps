FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 RAYON_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
WORKDIR /app
ARG ONNXRUNTIME_PACKAGE=onnxruntime==1.26.0
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt "${ONNXRUNTIME_PACKAGE}" \
    && pip install --no-cache-dir --no-deps rapid-latex-ocr==0.0.9
# Cap each ONNX session and avoid busy-waiting on a CPU-limited container.
RUN sed -i -e '/^from pathlib import Path/a import os' \
    -e '/EP_list = \[(cpu_ep, cpu_provider_options)\]/a\        if os.environ.get("LATEX_OCR_DEVICE") == "cuda":\n            EP_list.insert(0, "CUDAExecutionProvider")' \
    -e 's/num_threads: int = -1/num_threads: int = 2/' \
    -e '/self.sess_opt = SessionOptions()/a\        self.sess_opt.add_session_config_entry("session.intra_op.allow_spinning", "0")' \
    /usr/local/lib/python3.12/site-packages/rapid_latex_ocr/utils_load.py
COPY app.py ./
COPY static ./static
COPY weights ./weights
USER 65532:65532
EXPOSE 8080
HEALTHCHECK --interval=20s --timeout=3s --start-period=20s \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=2).close()"]
CMD ["gunicorn", "--bind", "0.0.0.0:8080", "--threads", "4", "--timeout", "60", "app:app"]
