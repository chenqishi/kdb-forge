from typing import Any
from typing import Dict
from typing import List
from kdb.shared.similarity.document_scope import wayfair_document_scope
import logging


def _wayfair_document_scope(row):
    client = row.get('client') or row.get('platform')
    metadata = row.get('ext_info')
    if (str(client or '').strip().casefold().partition('_')[0] == 'wayfair'
            and row.get('data_type') == 'qa' and row.get('from_type') in ('pdf', 'doc', 'html')
            and isinstance(metadata, dict) and metadata.get('from_file_name') and metadata.get('source_quote')):
        return wayfair_document_scope(metadata, row.get('title') or '')
    return None


def find_duplicates(self, data: Dict[str, Any], topK: int = 5,
                    is_need_llm: bool = True,
                    index_name: str = None,
                    exclude_self: bool = False,
                    is_only_title: bool = False,
                    basic_threshold: float = 0.7,
                    title_basic_threshold: float = 0.95
                    ) -> List[Dict[str, Any]]:
    """
    查找重复数据
    Args:
        data: 待查重的数据
        topK: 检索返回的候选结果数量
    Returns:
        List[Dict]: 重复数据列表
    """
    # 1. 首先处理输入数据
    processed_data = data.copy()
    if not self.process_one_data(processed_data):
        logging.error("处理待查重数据失败")
        return []

    # 2. 构建检索query
    query = {
        "query": processed_data.get('title', '') + ' ' + processed_data.get('content', ''),
    }

    # 如果有向量，添加向量检索
    if processed_data.get('indexes') and processed_data['indexes'][0].get('embedding'):
        query["vector"] = {
            "value": processed_data['indexes'][0]['embedding']
        }

    # 3. 添加属性过滤
    query["attribute"] = {
        "data_type": processed_data.get('data_type', 'unkonw')
    }

    # 4. 检索相似文档
    candidates = self.search_data(query, size=topK, index_names=index_name)
    scope = _wayfair_document_scope(processed_data)
    if scope is not None:
        candidates = [row for row in candidates if row.get('_id') == processed_data.get('_id')
                      or _wayfair_document_scope(row) == scope]

    # 5. 使用simility_tools进行精确判断
    duplicates = []
    candidate_titles = [candidate.get('title') for candidate in candidates]
    logging.debug(f"candidate_sim_titles: {candidate_titles}")
    pending = [candidate for candidate in candidates if candidate.get('_id') != processed_data.get('_id')]
    options = dict(is_need_llm=is_need_llm, is_only_title=is_only_title,
                   basic_threshold=basic_threshold, title_basic_threshold=title_basic_threshold)
    verdicts = iter(self.simility_tools.is_simility_knowledge_many(processed_data, pending, **options) if pending else [])
    for candidate in candidates:
        # 跳过自身
        if candidate.get('_id') == processed_data.get('_id'):
            if not exclude_self: # 如果不排除自身，则该数据为重复数据
                duplicates.append(candidate)
            logging.debug(f"数据{processed_data.get('_id')} 已存在")
            continue

        # 使用simility_tools判断是否相似
        if next(verdicts):
            duplicates.append(candidate)

    return duplicates
