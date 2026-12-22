FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg ca-certificates
COPY server.py .
CMD ["python", "server.py"]
