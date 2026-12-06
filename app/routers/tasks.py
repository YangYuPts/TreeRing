"""异步任务查询与手动重试（202 响应里的 task_id 对应此端点）。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app.auth import require_token
from app.errors import api_error

router = APIRouter(
    prefix="/api/v1/tasks",
    tags=["tasks"],
    dependencies=[Depends(require_token)],
)


@router.get("/{task_id}")
def get_task(task_id: str, request: Request) -> dict:
    task = request.app.state.worker.get_task(task_id)
    if task is None:
        raise api_error(404, "not_found", "任务不存在")
    return task


@router.post("/{task_id}/retry")
def retry_task(task_id: str, request: Request) -> dict:
    task = request.app.state.worker.retry(task_id)
    if task is None:
        raise api_error(404, "not_found", "任务不存在")
    return task
