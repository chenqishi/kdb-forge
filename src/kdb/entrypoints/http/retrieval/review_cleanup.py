"""Review actions on relationships already found by offline mining."""
import logging
import os
from typing import Literal, Optional, Union

from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
import requests

from kdb.retrieval.application import runtime
from kdb.retrieval.ingestion.similarity_cleanup import soft_delete_marked
from kdb.retrieval.ingestion.similarity_cleanup_store import CleanupStore
from kdb.shared.config.knowledge_cleanup import CleanupScope, QualityLevel


class ReviewCleanupRequest(CleanupScope):
    cleanup_policy: Literal['keep_preferred', 'reject_marked'] = 'keep_preferred'
    quality_level: Optional[QualityLevel] = Field(
        default=None, description='省略时 keep_preferred 选 high，reject_marked 选全部质量；显式 null 表示全部质量。')


class QueuedCleanup(BaseModel):
    model_config = ConfigDict(extra='allow')
    cleanup_policy: Literal['keep_preferred']
    task_id: str


class MarkedReview(BaseModel):
    cleanup_policy: Literal['reject_marked']
    client: str
    index: str
    data_type: Literal['qa', 'segment']
    quality_level: Optional[QualityLevel]
    dry_run: bool
    status: Literal['complete', 'partial', 'failed']
    scanned_count: int
    matched_count: int
    deleted: int
    rejected: int = Field(deprecated=True, description='兼容字段。软删除保留原审核状态，该计数固定为 0。')
    skipped: int
    failed: int
    unconfirmed: int


class ReviewCleanupResponse(BaseModel):
    code: int
    msg: str
    data: Union[QueuedCleanup, MarkedReview] = Field(discriminator='cleanup_policy')


def submit_preferred_cleanup(body):
    url = os.environ.get('KDB_TASK_SERVICE_URL', 'http://127.0.0.1:6000').rstrip('/') + '/start_task'
    options = body.model_dump(exclude={'cleanup_policy'}, exclude_unset=True)
    try:
        response = requests.post(url, json={'task_type': 'knowledge_similarity_cleanup', 'task_info': options},
                                 timeout=(3, 10), allow_redirects=False)
        receipt = response.json()
        if not isinstance(receipt, dict) or 'code' not in receipt or not isinstance(receipt.get('msg'), str):
            raise ValueError('invalid task receipt')
        if 400 <= response.status_code < 600:
            return JSONResponse(receipt, status_code=response.status_code)
        data = receipt.get('data')
        if (response.status_code != 200 or receipt['code'] != 0 or not isinstance(data, dict)
                or not isinstance(data.get('task_id'), str) or not data['task_id']):
            raise ValueError('missing task acknowledgment')
    except (requests.RequestException, ValueError):
        logging.getLogger(__name__).exception('Could not confirm cleanup task submission for %s', body.index)
        return JSONResponse({'code': 502, 'msg': '未能确认任务是否已提交，请先查看任务列表'}, status_code=502)
    return {**receipt, 'data': {**data, 'cleanup_policy': 'keep_preferred'}}


def knowledge_similarity_cleanup(body: ReviewCleanupRequest):
    if body.cleanup_policy == 'keep_preferred':
        return submit_preferred_cleanup(body)

    context = dict(cleanup_policy=body.cleanup_policy, client=body.client, index=body.index,
                   data_type=body.data_type, quality_level=body.quality_level, dry_run=body.dry_run)
    try:
        store = CleanupStore(runtime.SEARCH_DATA_INTERFACE.engine, body.index)
    except Exception:
        logging.getLogger(__name__).exception('Could not open review index %s', body.index)
        return JSONResponse({'code': 503, 'msg': '无法访问待审核知识',
                             'data': {**context, 'status': 'failed'}}, status_code=503)
    result = soft_delete_marked(store, data_type=body.data_type, quality_level=body.quality_level,
                                relations=body.relations, batch_size=body.batch_size, dry_run=body.dry_run)
    data = {**context, **result, 'rejected': 0}
    if result['status'] == 'failed':
        return JSONResponse({'code': 500, 'msg': '未能完成批量软删除，请核对已确认的数量', 'data': data}, status_code=500)
    message = '预览完成' if body.dry_run else '批量软删除已处理'
    return {'code': 0, 'msg': message, 'data': data}
