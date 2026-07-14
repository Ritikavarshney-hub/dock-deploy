import tempfile
from pathlib import Path

from jinja2 import Template

from app.models import Framework

FRAMEWORK_BASE_IMAGES = {
    Framework.torch: "pytorch/pytorch:2.3.0-cuda12.1-cudnn8-runtime",
    Framework.tensorflow: "tensorflow/tensorflow:2.16.1",
    Framework.sklearn: "python:3.11-slim",
}

_DOCKERFILE_TEMPLATE = Template(
    """FROM {{ base_image }}
WORKDIR /app
COPY requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt{% if extra_packages %} {{ extra_packages }}{% endif %}
COPY model/ ./model/
COPY {{ app_filename }} ./{{ app_filename }}
EXPOSE {{ port }}
CMD ["uvicorn", "{{ app_module }}:app", "--host", "0.0.0.0", "--port", "{{ port }}"]
"""
)

_TEMPLATED_FRAMEWORKS = {Framework.torch, Framework.tensorflow, Framework.sklearn}


def render_dockerfile(framework: Framework, app_filename: str, port: int) -> str:
    """Render the packaging Dockerfile for a given framework, per spec section 7.
    `framework=custom` has no template -- those deployments must supply their
    own Dockerfile (source_type=dockerfile upload)."""
    if app_filename not in ("app.py", "serve.py"):
        raise ValueError("app entrypoint file must be named app.py or serve.py")
    if framework not in _TEMPLATED_FRAMEWORKS:
        raise ValueError(f"no packaging template for framework={framework.value}; upload a Dockerfile instead")

    app_module = app_filename.removesuffix(".py")
    extra_packages = "scikit-learn joblib" if framework == Framework.sklearn else ""

    return _DOCKERFILE_TEMPLATE.render(
        base_image=FRAMEWORK_BASE_IMAGES[framework],
        app_filename=app_filename,
        app_module=app_module,
        port=port,
        extra_packages=extra_packages,
    )


def prepare_build_context(
    model_bytes: bytes,
    model_filename: str,
    app_bytes: bytes,
    app_filename: str,
    requirements_bytes: bytes,
    dockerfile_content: str,
) -> Path:
    """Assemble the on-disk build context matching the expected repo/upload
    layout (model/, app.py|serve.py, requirements.txt) plus a Dockerfile,
    ready to hand to the Docker build API. Caller is responsible for cleanup."""
    build_dir = Path(tempfile.mkdtemp(prefix="dockdeploy-build-"))
    (build_dir / "model").mkdir()
    (build_dir / "model" / model_filename).write_bytes(model_bytes)
    (build_dir / app_filename).write_bytes(app_bytes)
    (build_dir / "requirements.txt").write_bytes(requirements_bytes)
    (build_dir / "Dockerfile").write_text(dockerfile_content, encoding="utf-8")
    return build_dir
