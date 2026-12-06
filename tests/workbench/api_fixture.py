#!/usr/bin/env python3
"""测试夹具：用真实 FastAPI create_app 暴露 v1 响应形状给工作台。

只写临时工作区，不触碰任何真实作品或账号。用于 tests/workbench/run.py
的跨 HTTP 边界验收（books 信封、snapshot DTO、capabilities、costs、prices）。
"""
from __future__ import annotations

import argparse
import shutil
import tempfile
from pathlib import Path

import uvicorn
from fastapi.middleware.cors import CORSMiddleware

from cw_adapters.api.server import create_app
from cw_app.bootstrap import Application

AUTHOR_TOKEN = "workbench-http-fixture-author-token"


def build_app() -> tuple[Application, object, Path]:
    root = Path(tempfile.mkdtemp(prefix="cw-workbench-http-"))
    application = Application(root)
    book = application.create_book("真实 HTTP 作品")
    session = application.create_session(book_id=book["bookId"], label="真实 HTTP 会话")
    application.journal.add_message(
        session["sessionId"],
        role="user",
        text="真实 HTTP 快照消息：写第 18 章。",
        client_message_id="http-client-1",
        status="completed",
    )
    application.journal.add_message(
        session["sessionId"],
        role="assistant",
        text="真实 HTTP 助手回复：已读取当前章。",
        status="completed",
    )

    # 工作台会新建会话；测试夹具固定复用已写入消息的会话，便于验证 snapshot DTO。
    seeded_session = application.journal.session(session["sessionId"])
    application.create_session = lambda *, book_id=None, label="": seeded_session  # type: ignore[method-assign]

    # 工作台契约需要 pricing；夹具在测试进程内补上，不改 backend。
    application.capabilities = lambda: {  # type: ignore[method-assign]
        "contractMajor": 1,
        "buildId": "workbench-http-fixture",
        "generation": "G1",
        "hostVersion": "fixture/1",
        "available": {
            "models": True,
            "search": False,
            "authorChannel": True,
            "protectedInput": True,
            "filePicker": False,
            "notifications": False,
        },
        "degraded": [],
        "pricing": {
            "providers": [
                {
                    "providerId": "fixture-provider",
                    "label": "夹具供应商",
                    "models": [
                        {
                            "modelId": "http-model",
                            "label": "HTTP 夹具模型",
                            "hasPriceHistory": False,
                            "priceRev": 0,
                        }
                    ],
                }
            ]
        },
    }

    app = create_app(application, author_token=AUTHOR_TOKEN)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    return application, app, root


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()
    application, app, root = build_app()
    try:
        uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    finally:
        application.close()
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    main()
