FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /app

COPY Requirements.txt ./
RUN python -m pip install --no-cache-dir -r Requirements.txt \
    && mkdir -p Data Uploads \
    && chown 1000:1000 Data Uploads

COPY App.py Config.py I18n.py ./
COPY Templates/ Templates/
COPY Static/ Static/
RUN chmod -R a+rX Static Templates && chmod a+r *.py

USER 1000:1000
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/healthz', timeout=3).close()"]
CMD ["python", "-m", "waitress", "--listen=0.0.0.0:8000", "--threads=4", "App:App"]
