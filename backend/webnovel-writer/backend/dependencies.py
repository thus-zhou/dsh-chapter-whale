import logging
import os
from pathlib import Path
from typing import Optional
from urllib.parse import unquote
from fastapi import Header, Query, HTTPException

from services.projects_manager import validate_project_root_path

logger = logging.getLogger(__name__)


def _validate_project_root(path: Path) -> Path:
    """校验客户端传入的项目根目录，强制工作空间白名单与系统目录边界。"""
    try:
        return validate_project_root_path(path, allow_registered=True)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None


def get_project_root(
    project_root: Optional[str] = Query(None),
    x_project_root: Optional[str] = Header(None, alias="X-Project-Root")
) -> Path:
    """
    确定当前操作的项目根路径。
    优先级：
    1. URL 查询参数 project_root
    2. HTTP Header X-Project-Root
    3. 全局 projects_manager 记录的当前项目
    4. 报错（不再静默回退到默认路径）
    """
    # 1. 查询参数
    if project_root:
        return _validate_project_root(Path(project_root))

    # 2. Header 参数
    if x_project_root:
        if x_project_root.lower() not in ["null", "undefined", "none"]:
            try:
                decoded = unquote(x_project_root)
                path = _validate_project_root(Path(decoded))
                if not path.exists():
                    # 显式传入的项目路径失效时必须报错：静默回退到全局当前项目会
                    # 把章节/设定写入另一本书。
                    raise HTTPException(status_code=400, detail=f"项目路径不存在: {path}")
                return path
            except HTTPException:
                raise
            except (ValueError, OSError) as exc:
                logger.warning("X-Project-Root 解析失败: %s", exc)
                raise HTTPException(status_code=400, detail=f"无效的 X-Project-Root: {exc}") from None

    # 3. 后端全局状态
    try:
        from services import projects_manager
        current = projects_manager.get_current_project_path()

        if current and current.exists():
            return _validate_project_root(current)
    except ImportError:
        pass

    # 4. 报错，要求前端传递项目路径
    raise HTTPException(
        status_code=400,
        detail="未指定项目路径。请先在首页选择一个项目。"
    )
