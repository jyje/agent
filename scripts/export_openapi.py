import json
import os

os.environ.setdefault("AGENT_STATE_PATH", ":memory:")

from apps.api.fastapi.main import app  # noqa: E402

print(json.dumps(app.openapi(), indent=2))
