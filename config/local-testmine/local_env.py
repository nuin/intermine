"""Select the local Docker daemon and the test stack's generated settings."""

import json
import os
import re
import subprocess


def read_settings(state):
    return dict(
        line.split("=", 1) for line in (state / ".env").read_text().splitlines()
    )


def docker_environment(state):
    environment = os.environ.copy()
    context = environment.get("DOCKER_CONTEXT")
    endpoint = environment.get("DOCKER_HOST")
    if context or not endpoint:
        command = ["docker", "context", "inspect"]
        if context:
            command.append(context)
        command.extend(["--format", "{{json .Endpoints.docker.Host}}"])
        endpoint = json.loads(
            subprocess.run(command, check=True, capture_output=True, text=True).stdout
        )
    if not isinstance(endpoint, str) or not endpoint.startswith("unix:///"):
        raise ValueError(
            "A local Docker Unix socket is required; select a local Docker context"
        )
    password = read_settings(state)["TESTMINE_DB_PASSWORD"]
    if not re.fullmatch(r"[A-Za-z0-9_-]+", password):
        raise ValueError("Invalid generated local database password")
    for name in list(environment):
        if name.startswith(("COMPOSE_", "TESTMINE_")) or name in {
            "DOCKER_CONTEXT",
            "DOCKER_TLS_VERIFY",
            "DOCKER_CERT_PATH",
        }:
            environment.pop(name)
    environment.update(
        {
            "DOCKER_HOST": endpoint,
            "BUILDX_BUILDER": "default",
            "TESTMINE_STATE": str(state.resolve()),
            "TESTMINE_DB_PASSWORD": password,
        }
    )
    return environment
