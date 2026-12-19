"""Run the pinned, loopback-only Langfuse Gateway smoke lab."""

import argparse
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.request import urlopen

import httpx

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / ".langfuse-lab"
FIXTURE = ROOT / "tests" / "fixtures" / "langfuse"
VERSION = "4.97.0"
DEFAULT_PROJECT = "agent-workbench-langfuse"
MODELS = {
    "fixture-openai": ("OPENAI", "gpt-4.1-mini"),
    "fixture-anthropic": ("ANTHROPIC", "claude-sonnet-4-6"),
}


@dataclass(frozen=True)
class Lab:
    project: str
    port: int
    live_model: str | None = None

    @property
    def state(self) -> Path:
        return STATE if self.project == DEFAULT_PROJECT else STATE / self.project

    @property
    def web(self) -> str:
        return f"http://localhost:{self.port}"

    @property
    def gateway(self) -> str:
        return f"http://127.0.0.1:{self.port + 1}"


def write_private(path: Path, content: str) -> None:
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(content)
            file.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def settings(lab: Lab) -> dict[str, str]:
    return {
        key: value.strip("'")
        for line in (lab.state / ".env").read_text().splitlines()
        if line.startswith("LANGFUSE_INIT_")
        for key, value in [line.split("=", 1)]
    }


def prepare(lab: Lab) -> None:
    STATE.mkdir(mode=0o700, exist_ok=True)
    lab.state.mkdir(mode=0o700, exist_ok=True)
    original = lab.state / "official.yml"
    if not original.exists():
        url = f"https://raw.githubusercontent.com/langfuse/langfuse/v{VERSION}/docker-compose.yml"
        cached = STATE / "official.yml"
        if cached.exists() and lab.live_model:
            original.write_bytes(cached.read_bytes())
        else:
            with urlopen(url, timeout=30) as response:
                original.write_bytes(response.read())

    env_file = lab.state / ".env"
    if env_file.exists():
        return
    jwt_key = subprocess.check_output(
        ["openssl", "ecparam", "-name", "prime256v1", "-genkey", "-noout"],
        text=True,
    ).strip()
    env = {
        "LANGFUSE_IMAGE_TAG": VERSION,
        "LANGFUSE_FIXTURE_PATH": str(FIXTURE / "upstream.py"),
        "NEXTAUTH_URL": lab.web,
        "NEXTAUTH_SECRET": secrets.token_hex(32),
        "SALT": secrets.token_hex(32),
        "ENCRYPTION_KEY": secrets.token_hex(32),
        "LANGFUSE_AI_GATEWAY_PUBLIC_URL": lab.gateway,
        "LANGFUSE_AI_GATEWAY_SERVICE_KEY": secrets.token_hex(32),
        "LANGFUSE_AI_GATEWAY_JWT_PRIVATE_KEY": jwt_key,
        "LANGFUSE_S3_MEDIA_UPLOAD_ENDPOINT": f"http://localhost:{lab.port + 2}",
        "TELEMETRY_ENABLED": "false",
        "LANGFUSE_INIT_ORG_ID": "agent-lab",
        "LANGFUSE_INIT_ORG_NAME": "Agent Lab",
        "LANGFUSE_INIT_PROJECT_ID": "agent-traces",
        "LANGFUSE_INIT_PROJECT_NAME": "Agent Traces",
        "LANGFUSE_INIT_USER_EMAIL": "local-admin@example.test",
        "LANGFUSE_INIT_USER_PASSWORD": secrets.token_hex(16),
        "LANGFUSE_INIT_PROJECT_PUBLIC_KEY": "pk-lf-" + secrets.token_hex(16),
        "LANGFUSE_INIT_PROJECT_SECRET_KEY": "sk-lf-" + secrets.token_hex(16),
    }
    write_private(env_file, "".join(f"{key}='{value}'\n" for key, value in env.items()))


def compose(lab: Lab, *args: str) -> None:
    base = lab.state / "official.yml"
    variables = set(re.findall(r"\$\{([A-Z_0-9]+)", base.read_text())) | {
        "LANGFUSE_FIXTURE_PATH"
    }
    env = {key: value for key, value in os.environ.items() if key not in variables}
    env.update(
        LANGFUSE_LAB_UPSTREAM="host.docker.internal"
        if lab.live_model
        else "agent-fixture",
        LANGFUSE_LAB_WEB_PORT=str(lab.port),
        LANGFUSE_LAB_GATEWAY_PORT=str(lab.port + 1),
        LANGFUSE_LAB_OBJECT_PORT=str(lab.port + 2),
        NEXTAUTH_URL=lab.web,
        LANGFUSE_AI_GATEWAY_PUBLIC_URL=lab.gateway,
        LANGFUSE_S3_MEDIA_UPLOAD_ENDPOINT=f"http://localhost:{lab.port + 2}",
    )
    subprocess.run(
        [
            "docker",
            "compose",
            "-p",
            lab.project,
            "--env-file",
            str(lab.state / ".env"),
            "-f",
            str(base),
            "-f",
            str(FIXTURE / "compose.override.yml"),
            *args,
        ],
        env=env,
        check=True,
    )


def key_is_current(lab: Lab, key_file: Path) -> bool:
    if not key_file.exists():
        return False
    key = key_file.read_text().strip()
    response = httpx.get(
        f"{lab.gateway}/openai/v1/models",
        headers={"Authorization": f"Bearer {key}"},
        timeout=30,
        trust_env=False,
    )
    if response.status_code in (401, 403):
        return False
    response.raise_for_status()
    return True


def provision(lab: Lab) -> None:
    env = settings(lab)
    org = {"orgId": env["LANGFUSE_INIT_ORG_ID"]}
    key_file = lab.state / "gateway.key"
    with httpx.Client(base_url=lab.web, timeout=30, trust_env=False) as client:
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            try:
                response = client.get("/api/auth/csrf", timeout=8)
                if response.is_success:
                    csrf = response.json()["csrfToken"]
                    break
            except (httpx.TransportError, ValueError, KeyError):
                pass
            time.sleep(1)
        else:
            raise RuntimeError(f"Langfuse Web did not become ready at {lab.web}")

        client.post(
            "/api/auth/callback/credentials",
            data={
                "csrfToken": csrf,
                "email": env["LANGFUSE_INIT_USER_EMAIL"],
                "password": env["LANGFUSE_INIT_USER_PASSWORD"],
                "json": "true",
                "callbackUrl": lab.web,
            },
        ).raise_for_status()
        if not client.get("/api/auth/session").json().get("user"):
            raise RuntimeError(
                "Could not establish a session for the generated lab admin"
            )

        def call(name: str, args: dict, *, read: bool = False):
            # The pinned Web image uses SuperJSON for its administration UI.
            payload = {"json": {**org, **args}}
            if "expectedUpdatedAt" in args:
                payload["meta"] = {"values": {"expectedUpdatedAt": ["Date"]}, "v": 1}
            path = "/api/trpc/aiGateway." + name
            reply = (
                client.get(path, params={"input": json.dumps(payload)})
                if read
                else client.post(path, json=payload)
            )
            if not reply.is_success:
                raise RuntimeError(
                    f"Langfuse lab setup {name} returned HTTP {reply.status_code}"
                )
            data = reply.json()["result"]["data"]
            return data["json"]

        call(
            "updateConfig",
            {
                "defaultIngestionProjectId": env["LANGFUSE_INIT_PROJECT_ID"],
                "ingestionMode": "USAGE",
            },
        )
        connections = {
            item["name"]: item
            for item in call("listConnections", {}, read=True)["data"]
        }
        models = (
            {"local-llama": ("OPENAI", lab.live_model)} if lab.live_model else MODELS
        )
        for name, (provider, model) in models.items():
            if name not in connections:
                connections[name] = call(
                    "createConnection",
                    {
                        "name": name,
                        "provider": provider,
                        "credential": "local-no-auth"
                        if lab.live_model
                        else "fixture-key",
                        "baseURL": "http://host.docker.internal:18368/v1"
                        if lab.live_model
                        else "http://agent-fixture:8080/v1",
                    },
                )
            conn = connections[name]
            if model not in conn["customModels"]:
                call(
                    "addConnectionCustomModel",
                    {
                        "id": conn["id"],
                        "model": model,
                        "expectedUpdatedAt": conn["updatedAt"],
                    },
                )
        allowed = [f"{name}:{model}" for name, (_, model) in models.items()]
        policies = call("modelAccessPolicies.list", {}, read=True)
        call(
            "modelAccessPolicies.update",
            {
                "id": policies["defaultPolicyId"],
                "name": "Default",
                "onlyPricedModels": False,
                "allowedModels": allowed,
                "assignments": [{"scope": "ORGANIZATION"}],
            },
        )
        if not key_is_current(lab, key_file):
            key = call(
                "createApiKey",
                {
                    "name": "Agent Workbench lab",
                    "allowedModels": allowed,
                    "issuedAs": "serviceAccount",
                },
            )
            secret = next(
                (
                    key[field]
                    for field in ("secretKey", "secret", "key", "plaintextKey")
                    if isinstance(key.get(field), str)
                ),
                None,
            )
            if secret is None:
                raise RuntimeError("Langfuse did not return a Gateway key")
            write_private(key_file, secret)


def run_smoke(lab: Lab, container_api: bool) -> None:
    env = settings(lab)
    child_env = {
        **os.environ,
        "LANGFUSE_PROJECT_ID": env["LANGFUSE_INIT_PROJECT_ID"],
        "LANGFUSE_PUBLIC_KEY": env["LANGFUSE_INIT_PROJECT_PUBLIC_KEY"],
        "LANGFUSE_SECRET_KEY": env["LANGFUSE_INIT_PROJECT_SECRET_KEY"],
        "LANGFUSE_GATEWAY_KEY": (lab.state / "gateway.key").read_text().strip(),
    }
    subprocess.run(
        [
            sys.executable,
            "-m",
            "scripts.check_langfuse_gateway",
            "--web",
            lab.web,
            "--gateway",
            lab.gateway,
            "--openai-model",
            "fixture-openai:gpt-4.1-mini",
            "--anthropic-model",
            "fixture-anthropic:claude-sonnet-4-6",
            *(["--docker-network", f"{lab.project}_default"] if container_api else []),
        ],
        env=child_env,
        cwd=ROOT,
        check=True,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["start", "test", "run", "stop"])
    parser.add_argument("--project", default=DEFAULT_PROJECT)
    parser.add_argument("--port-base", type=int, default=18320)
    parser.add_argument(
        "--container-api",
        action="store_true",
        help="Run the probe through the deployment API image",
    )
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", args.project):
        parser.error("project must be a valid Docker Compose project name")
    if not 1024 <= args.port_base <= 65533:
        parser.error("port-base must leave three available non-privileged ports")
    lab = Lab(args.project, args.port_base)
    if args.action in ("start", "run"):
        prepare(lab)
        compose(lab, "up", "-d", "--wait", "--wait-timeout", "180")
        provision(lab)
        print(f"Langfuse Web: {lab.web}\nGateway: {lab.gateway}", flush=True)
    if args.action in ("test", "run"):
        run_smoke(lab, args.container_api)
    if args.action == "stop":
        compose(lab, "stop")


if __name__ == "__main__":
    main()
