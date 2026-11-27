FROM gradle:8.14.7-jdk21
USER root
RUN apt-get update \
    && apt-get install --no-install-recommends -y python3 curl \
    && rm -rf /var/lib/apt/lists/*
