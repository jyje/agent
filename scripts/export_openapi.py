import json

from apps.api.fastapi.main import app

print(json.dumps(app.openapi(), indent=2))
