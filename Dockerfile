FROM python:3.12-slim
WORKDIR /app
COPY server/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home artifact && mkdir /data && chown artifact /data
COPY server/ server/
USER artifact
EXPOSE 8000
CMD ["python", "-m", "server"]
