import tempfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app import app
from backend.auth import AuthStore


def authenticated_client(testcase):
    """Exercise real authentication for existing API regression tests."""
    directory = tempfile.TemporaryDirectory()
    testcase.addCleanup(directory.cleanup)
    store = AuthStore(Path(directory.name) / 'auth.sqlite3')
    store.create_user('api-test@example.com', 'Test-only-password-123!')
    state_patch = patch.object(app.state, 'auth_store', store)
    state_patch.start()
    testcase.addCleanup(state_patch.stop)
    client = TestClient(app)
    testcase.addCleanup(client.close)
    response = client.post('/api/auth/login', json={'email':'api-test@example.com', 'password':'Test-only-password-123!'})
    testcase.assertEqual(response.status_code, 200, response.text)
    return client
