FROM python:3.12-slim
WORKDIR /app
COPY agent ./agent
COPY server.py .
ENV PORT=8080 SENTINEL_STATE=/tmp/state.json
EXPOSE 8080
CMD ["python3","server.py"]
