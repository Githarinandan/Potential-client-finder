import os, tempfile, pytest
_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
os.environ.update(GEMINI_API_KEY="test-key", GEMINI_MODEL="test-model", TAVILY_API_KEY="test-tavily")

from app.database.database import init_db, Base, engine  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(engine); init_db(); yield


@pytest.fixture
def client():
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c:
        yield c
