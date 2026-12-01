"""Validate Docker development settings locally without contacting providers."""

import os
from urllib.parse import urlsplit

from pydantic import ValidationError

from app.tool_settings import ToolSettings


def main() -> None:
    required = (
        "TRAVEL_LLM_BASE_URL",
        "TRAVEL_LLM_MODEL",
        "TRAVEL_LLM_API_KEY",
        "TRAVEL_AMAP_WEB_SERVICE_KEY",
    )
    missing = [name for name in required if not os.environ.get(name, "").strip()]
    if missing:
        raise SystemExit(
            f"Docker Development: missing {', '.join(missing)} in the backend "
            "environment file. See docs/DEPLOYMENT.md."
        )
    try:
        settings = ToolSettings()
    except ValidationError as exc:
        for error in exc.errors(include_input=False, include_context=False):
            field = ".".join(str(part) for part in error["loc"]) or "provider settings"
            print(f"Docker Development: {field}: {error['msg']}", flush=True)
        raise SystemExit(
            "Check the backend environment file and docs/DEPLOYMENT.md."
        ) from None

    try:
        endpoint = urlsplit(settings.llm_base_url or "")
        if (
            endpoint.scheme == "https"
            and endpoint.hostname
            and endpoint.username is None
            and endpoint.password is None
            and not endpoint.query
            and not endpoint.fragment
        ):
            return
    except ValueError:
        pass
    raise SystemExit(
        "Docker Development: TRAVEL_LLM_BASE_URL must be a credential-free HTTPS URL."
    )


if __name__ == "__main__":
    main()
