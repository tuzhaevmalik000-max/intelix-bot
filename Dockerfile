FROM python:3.12-slim
WORKDIR /app
COPY bot.py .
RUN mkdir -p /data
ENV DB=/data/intelix.db
CMD ["python", "-u", "bot.py"]
