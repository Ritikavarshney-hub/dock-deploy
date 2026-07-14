import shutil

import pytest

from app.models import Framework
from app.packaging import prepare_build_context, render_dockerfile


def test_render_dockerfile_torch():
    d = render_dockerfile(Framework.torch, "app.py", 8000)
    assert "FROM pytorch/pytorch:" in d
    assert "COPY model/ ./model/" in d
    assert "COPY app.py ./app.py" in d
    assert 'CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]' in d


def test_render_dockerfile_tensorflow_with_serve_entrypoint():
    d = render_dockerfile(Framework.tensorflow, "serve.py", 9000)
    assert "FROM tensorflow/tensorflow:" in d
    assert 'CMD ["uvicorn", "serve:app", "--host", "0.0.0.0", "--port", "9000"]' in d


def test_render_dockerfile_sklearn_includes_extra_packages():
    d = render_dockerfile(Framework.sklearn, "app.py", 8000)
    assert "FROM python:3.11-slim" in d
    assert "scikit-learn joblib" in d


def test_render_dockerfile_custom_framework_has_no_template():
    with pytest.raises(ValueError):
        render_dockerfile(Framework.custom, "app.py", 8000)


def test_render_dockerfile_rejects_bad_entrypoint_name():
    with pytest.raises(ValueError):
        render_dockerfile(Framework.torch, "main.py", 8000)


def test_prepare_build_context_layout():
    build_dir = prepare_build_context(
        model_bytes=b"fake-model-bytes",
        model_filename="model.pt",
        app_bytes=b"from fastapi import FastAPI\napp = FastAPI()\n",
        app_filename="app.py",
        requirements_bytes=b"fastapi\nuvicorn\ntorch\n",
        dockerfile_content="FROM scratch\n",
    )
    try:
        assert (build_dir / "model" / "model.pt").read_bytes() == b"fake-model-bytes"
        assert (build_dir / "app.py").exists()
        assert (build_dir / "requirements.txt").exists()
        assert (build_dir / "Dockerfile").read_text() == "FROM scratch\n"
    finally:
        shutil.rmtree(build_dir, ignore_errors=True)
