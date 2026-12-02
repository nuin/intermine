FROM gradle:8.14.7-jdk21
USER root
RUN apt-get update \
    && apt-get install --no-install-recommends -y python3 postgresql-client curl \
    && rm -rf /var/lib/apt/lists/*
USER gradle
WORKDIR /work
ENTRYPOINT ["python3", "/work/config/pipeline.py"]
