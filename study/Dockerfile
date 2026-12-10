FROM python:3.12-slim
WORKDIR /app
COPY study/requirements.txt /app/study/requirements.txt
# Optional trusted CA bundle for enterprise build proxies. It is never copied into the image.
RUN --mount=type=secret,id=build_ca \
    if [ -f /run/secrets/build_ca ]; then \
      PIP_CERT=/run/secrets/build_ca pip install --no-cache-dir -r study/requirements.txt; \
    else \
      pip install --no-cache-dir -r study/requirements.txt; \
    fi
COPY study /app/study
# Mount a persistent volume at /data. Never bake participant data into the image.
RUN chmod -R a+rX /app/study && \
    useradd --uid 10001 --create-home researcher && \
    mkdir -p /data && chown researcher /data
USER researcher
ENV STUDY_DATABASE=/data/study.sqlite3 STUDY_CONFIG=/data/config.toml STUDY_INITIALIZE_CONFIG=1 STUDY_SECURE_COOKIE=1
EXPOSE 3000
CMD ["python", "-m", "study"]
