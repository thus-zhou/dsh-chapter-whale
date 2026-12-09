"""Standalone runner for the v1 API and workbench build.

Usage:
  PYTHONPATH=backend python -m cw_app.server --workspace ./ws --port 18766 \
      --model openai --base-url https://api.example.com/v1 --model-id deepseek-chat
The workbench build (if present) is served at /workbench/.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import threading
import time
from pathlib import Path

from cw_adapters.api.server import create_app, AUTHOR_HEADER
from cw_adapters.models.fake import FakeModel
from cw_adapters.models.openai_compatible import OpenAICompatibleModel
from cw_adapters.secrets.vault import ScryptCodec, SecretVault
from cw_app.bootstrap import Application


def build_model(args):
    if args.model == "openai":
        if not args.base_url or not args.model_id:
            raise SystemExit("--base-url and --model-id are required for --model openai")
        key = os.environ.get(args.api_key_env, "")
        if not key:
            raise SystemExit(f"set {args.api_key_env} in the environment; keys never go on the command line")
        return OpenAICompatibleModel(
            provider_id=args.provider_id, base_url=args.base_url, api_key=key,
            model_catalog=[{"modelId": args.model_id, "displayName": args.model_id}],
        )
    return FakeModel([{"text": "当前构建使用离线假模型，请在设置中选择真实模型。"}])


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace", required=True)
    parser.add_argument("--port", type=int, default=18766)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--model", choices=["fake", "openai"], default="fake")
    parser.add_argument("--provider-id", default="compat")
    parser.add_argument("--base-url")
    parser.add_argument("--model-id")
    parser.add_argument("--api-key-env", default="CW_MODEL_API_KEY")
    parser.add_argument("--author-token-env", default="CW_AUTHOR_TOKEN")
    parser.add_argument("--no-jobs", action="store_true", help="disable the in-process job runner")
    parser.add_argument("--job-interval", type=float, default=30.0)
    args = parser.parse_args(argv)

    import uvicorn
    from fastapi.staticfiles import StaticFiles

    app_services = Application(args.workspace, model=build_model(args))
    token = os.environ.get(args.author_token_env) or None
    if not token:
        raise SystemExit(f"set {args.author_token_env}; generated author tokens are never printed to stdout")
    web = create_app(app_services, author_token=token)
    dist = Path(__file__).resolve().parents[2] / "packages" / "workbench" / "dist"
    if dist.is_dir():
        web.mount("/workbench", StaticFiles(directory=str(dist), html=True), name="workbench")
    print(json.dumps({"authorChannelHeader": AUTHOR_HEADER,
                      "authorToken": None,
                      "tokenSource": "env",
                      "workbench": dist.is_dir(),
                      "jobs": not args.no_jobs}, ensure_ascii=False))
    if not args.no_jobs:
        from cw_app.worker import JobRunner

        def jobs_loop() -> None:
            runner = JobRunner(app_services)
            while True:
                try:
                    app_services.run_queued(limit=1)
                    runner.tick(owner=f"server:{os.getpid()}", limit=2)
                except Exception:
                    logging.getLogger(__name__).exception("background jobs iteration failed")
                time.sleep(max(1.0, args.job_interval))

        threading.Thread(target=jobs_loop, name="chapterwhale-jobs", daemon=True).start()
    uvicorn.run(web, host=args.host, port=args.port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
