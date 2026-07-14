import docker

_client: docker.DockerClient | None = None


def get_docker_client() -> docker.DockerClient:
    """Lazy singleton: don't fail app startup (e.g. auth-only requests)
    just because the Docker daemon isn't reachable yet."""
    global _client
    if _client is None:
        _client = docker.from_env()
    return _client
