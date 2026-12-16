FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
# Verify the calculation engine and every page before replacing the running service.
RUN python -m pip install --no-cache-dir pytest && \
    python -m compileall -q app.py packfit scripts && \
    python -m pytest -q tests && \
    python -m pip uninstall -y pytest
RUN useradd --create-home --uid 10001 appuser && chown -R appuser:appuser /app
USER appuser
ENV HOME=/home/appuser
EXPOSE 8501
CMD ["sh","-c","exec streamlit run app.py --server.address=0.0.0.0 --server.port=${PORT:-8501} --server.headless=true"]
