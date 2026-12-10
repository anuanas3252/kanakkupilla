"""Write the OpenAPI document of the API app to a file (AD-19, FRE-05, CON-08).

    python -m kanakku.entrypoints.export_openapi ../packages/api-client/openapi.json

`make gen-client` runs this from backend/, then generates the web client from the file.
The document is `build_app(offline_settings()).openapi()` as JSON with sorted keys, two
spaces of indent, and a final newline, so the same code always gives the same bytes.

The export runs in CI and on a laptop with no database and no secret files. The app
opens no connection while it is built, so `offline_settings` names a host that does not
exist and carries a made-up key. Nothing here is ever used to serve a request.
"""

import argparse
import base64
import json
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Final

from pydantic import SecretStr

from kanakku.entrypoints.api import build_app
from kanakku.platform.config import Settings

OFFLINE_HOST: Final = "offline"
# The migrations folder of backend/: `build_app` reads its head revision once.
ALEMBIC_DIR: Final = Path(__file__).resolve().parents[3] / "alembic"
# 32 bytes, as the key ring requires. It seals nothing.
_DUMMY_KEY: Final = bytes(range(32))


def offline_settings() -> Settings:
    """Settings that build the app and connect to nothing.

    The key is a dummy and the host does not resolve. The secrets directory is an empty
    one, so no file is read from `/run/secrets`.
    """
    with tempfile.TemporaryDirectory() as no_secrets:
        return Settings(
            environment="dev",
            public_origin="https://offline.test",
            db_host=OFFLINE_HOST,
            db_user="kanakku_api",
            db_password=SecretStr(OFFLINE_HOST),
            app_encryption_key=SecretStr(
                f"1:{base64.b64encode(_DUMMY_KEY).decode('ascii')}"
            ),
            alembic_dir=ALEMBIC_DIR,
            _secrets_dir=no_secrets,
        )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="export_openapi",
        description="Write the OpenAPI document of the API app, as JSON, to a file.",
    )
    parser.add_argument("path", type=Path, help="the file to write")
    args = parser.parse_args(argv)

    app = build_app(offline_settings())
    try:
        document = app.openapi()
    finally:
        app.state.engine.dispose()
    text = json.dumps(document, sort_keys=True, indent=2) + "\n"
    args.path.write_text(text, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
