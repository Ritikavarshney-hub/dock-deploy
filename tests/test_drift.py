import uuid
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException
from sqlalchemy.exc import SQLAlchemyError

from app.drift import commit_or_drift
from app.models import Deployment


def test_commit_or_drift_raises_500_and_rolls_back_on_commit_failure():
    deployment = Deployment(id=uuid.uuid4())
    db = MagicMock()
    db.commit.side_effect = SQLAlchemyError("connection lost")

    with pytest.raises(HTTPException) as exc_info:
        commit_or_drift(db, deployment, "stop")

    assert exc_info.value.status_code == 500
    assert "reconcile" in exc_info.value.detail.lower()
    db.rollback.assert_called_once()


def test_commit_or_drift_succeeds_normally():
    deployment = Deployment(id=uuid.uuid4())
    db = MagicMock()

    commit_or_drift(db, deployment, "stop")

    db.commit.assert_called_once()
    db.rollback.assert_not_called()
