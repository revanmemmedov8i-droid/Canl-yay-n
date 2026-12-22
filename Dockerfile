FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg ca-certificates chromium xvfb pulseaudio pulseaudio-utils fonts-dejavu fonts-noto-color-emoji
RUN useradd -m app
COPY server.py /app/server.py
USER app
CMD ["python", "/app/server.py"]
