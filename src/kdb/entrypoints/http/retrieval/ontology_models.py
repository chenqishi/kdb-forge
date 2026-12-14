"""HTTP shapes for complete ontology resources; row controls stay outside data_json."""
from typing import Annotated, Any, Dict, List, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field

from kdb.retrieval.ontology.schema import (DEFAULT_AUDIT_STATUS, DEFAULT_STATUS, MAX_SEARCH_TOP_K,
                                           SCOPE_CODE_PATTERN)

ScopeCode = Annotated[str, Field(max_length=64, pattern=SCOPE_CODE_PATTERN)]
Revision = Annotated[int, Field(strict=True, ge=1)]
OntologyID = Annotated[str, Field(strict=True, pattern=r"^[0-9a-f]{32}$", description="本体标识，32位小写十六进制 UUID")]
OntologyStatus = Literal["active", "inactive"]
AuditStatus = Literal["pending", "approved", "rejected"]
AuditFilter = Literal["pending", "approved", "rejected", "all"]


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class InsertOntologyRequest(_Request):
    data_json: Any
    app: ScopeCode = Field(default="", description="应用ID（rf_app_info.id）；空串表示客户级/公用，非空时 data_json.client 不能为空，不接受 all")
    status: OntologyStatus = Field(default=DEFAULT_STATUS, description="生效状态：active启用，inactive停用")
    audit_status: AuditStatus = Field(default=DEFAULT_AUDIT_STATUS, description="审核状态：pending未审核，approved通过，rejected驳回；默认未审核")


class GetOntologyRequest(_Request):
    ontology_id: OntologyID
    app: Optional[ScopeCode] = Field(default=None, description="可选应用ID；不传不限制，显式传入不匹配返回404，不接受 all")


class UpdateOntologyRequest(InsertOntologyRequest):
    ontology_id: OntologyID
    revision: Revision
    app: Optional[ScopeCode] = Field(default=None, description="可选应用ID；不可修改，显式传入与当前行不同返回409，不接受 all")
    data_json: Any = Field(default=None, description="仅更新状态时可省略；提供时必须为完整本体文档，不能为null")
    status: Optional[OntologyStatus] = Field(default=None, description="缺省保留当前生效状态")
    audit_status: Optional[AuditStatus] = Field(default=None, description="可独立更新审核状态；省略时，正文替换重置为未审核，仅改状态则保留")


class UpdateOntologyStatusRequest(GetOntologyRequest):
    status: OntologyStatus = Field(description="仅修改生效状态；审核状态通过update_ontology修改")
    revision: Revision


class DeleteOntologyRequest(GetOntologyRequest):
    revision: Optional[Revision] = None


class SelectOntologyRequest(_Request):
    client: ScopeCode = ""
    product: ScopeCode = ""
    app: ScopeCode = Field(default="", description="可选应用ID（rf_app_info.id）；非空时必须同时提供 client，不接受 all")
    name: Optional[str] = Field(default=None, max_length=255)
    include_document: bool = True


class OntologyErrorBody(BaseModel):
    success: bool = False
    code: str
    message: str
    details: List[Dict[str, Any]] = Field(default_factory=list)


class OntologySelectionBase(BaseModel):
    ontology_id: str
    client: str
    product: str
    app: str
    name: str
    status: OntologyStatus = Field(description="生效状态：active启用，inactive停用")
    audit_status: AuditStatus = Field(description="审核状态：pending未审核，approved通过，rejected驳回")
    revision: int
    update_time: str


class OntologySummary(OntologySelectionBase):
    create_time: str


class OntologyMeta(OntologySummary):
    document_bytes: int = Field(description="完整文档的紧凑 UTF-8 字节数")
    del_flag: Optional[int] = None


class OntologyFull(OntologyMeta):
    alias_name: List[str]
    description: str
    del_flag: int
    data_json: Dict[str, Any] = Field(description="完整本体文档，结构定义见 ontology.schema.json")


class OntologyListItem(OntologySummary):
    alias_name: List[str]
    description: str


class ObjectTypeOutline(BaseModel):
    name: str
    description: str
    attribute_count: int
    attribute_names: List[str]


class OntologyCounts(BaseModel):
    object_types: int
    relations: int
    value_sets: int
    rules: int
    terms: int
    attributes: int


class OntologyOutlineContent(BaseModel):
    object_types: List[ObjectTypeOutline]
    counts: OntologyCounts


class OntologyOutline(OntologySelectionBase):
    outline: OntologyOutlineContent


class SelectedOntologyDocument(OntologySelectionBase):
    data_json: Dict[str, Any] = Field(description="选中行的完整本体文档，不与其他作用域合并")


class OntologyScope(BaseModel):
    client: str
    product: str
    app: str


class _Success(BaseModel):
    success: bool = True
    message: str = ""


class InsertOntologyResponse(_Success):
    ontology: OntologyMeta


class DetailResponse(_Success):
    ontology: Union[OntologyFull, OntologyOutline]


class DocumentResponse(_Success):
    ontology_id: str
    app: str
    status: OntologyStatus
    audit_status: AuditStatus
    revision: int
    document: Dict[str, Any]


class MutationResponse(_Success):
    ontology: OntologyMeta
    deleted: Optional[bool] = None


class ListResponse(_Success):
    total: int
    page: int
    page_size: int
    items: List[OntologyListItem]


class SelectResponse(_Success):
    scope: Literal["app_client_product", "app_client", "client_product", "client", "industry", "global", "none"]
    fallback: bool
    request: OntologyScope
    ontology: Optional[Union[SelectedOntologyDocument, OntologyOutline]]


class MetaResponse(_Success):
    schema_version: str
    status_values: List[str]
    audit_status_values: List[str]
    scope_values: List[str]
    data_types: List[str]
    item_types: List[str]
    cardinalities: List[str]
    severities: List[str]
    reserved_fields: List[str]
    limits: Dict[str, int]


NodeID = Annotated[str, Field(strict=True, pattern=r"^[0-9a-f]{32}$", description="本体节点标识，32位小写十六进制 UUID")]
NodeType = Literal["object_type", "relation", "value_set", "rule", "term", "manifest"]
BusinessNodeType = Literal["object_type", "relation", "value_set", "rule", "term"]
UsageType = Literal["retrieval", "answer_context", "answer_policy", "routing", "modeling"]


class GetOntologyNodeRequest(_Request):
    node_id: NodeID
    app: Optional[ScopeCode] = Field(default=None, description="可选应用ID；不传不限制，显式传入不匹配返回404，不接受 all")


class UpsertOntologyNodeRequest(_Request):
    node_type: NodeType
    data_json: Any
    client: ScopeCode = ""
    product: ScopeCode = ""
    app: ScopeCode = Field(default="", description="应用ID（rf_app_info.id）；非空时 client 不能为空，不接受 all")
    ontology_id: Optional[OntologyID] = Field(default=None, description="所属本体ID；新建首个节点时可省略由系统生成")
    ontology_name: Optional[str] = Field(default=None, max_length=255, description="新建首个非manifest节点时的默认本体名称")
    node_id: Optional[NodeID] = Field(default=None, description="更新已有节点时传入")
    revision: Optional[Revision] = Field(default=None, description="更新已有节点时的乐观锁版本")
    usages: Optional[List[UsageType]] = Field(default=None, description="消费用途列表；省略按节点类型填默认值")
    scenes: Optional[List[str]] = Field(default=None, description="业务适用场景标签列表；空列表表示通用")
    parent_node_ids: Optional[List[NodeID]] = Field(default=None, description="显式父节点node_id数组；省略或空列表表示由关系自动推导或为顶点")
    status: Optional[OntologyStatus] = None
    audit_status: Optional[AuditStatus] = None


class AuditOntologyNodeItem(_Request):
    node_id: NodeID
    revision: Revision
    app: Optional[ScopeCode] = None
    status: Optional[OntologyStatus] = None
    audit_status: Optional[AuditStatus] = None
    usages: Optional[List[UsageType]] = None
    scenes: Optional[List[str]] = None
    parent_node_ids: Optional[List[NodeID]] = None


class AuditOntologyNodesRequest(_Request):
    items: List[AuditOntologyNodeItem] = Field(min_length=1, max_length=100)


class DeleteOntologyNodeRequest(_Request):
    node_id: NodeID
    revision: Optional[Revision] = None
    app: Optional[ScopeCode] = None
    force: bool = False


class SearchOntologyNodesRequest(_Request):
    client: ScopeCode = ""
    product: ScopeCode = ""
    app: ScopeCode = Field(default="", description="可选应用ID（rf_app_info.id）；非空时必须同时提供 client，不接受 all")
    query: str = Field(default="", max_length=2000)
    name: Optional[str] = Field(default=None, max_length=255)
    usage: Optional[UsageType] = Field(default="retrieval", description="按单消费用途筛选，默认 retrieval；传 null 不过滤")
    usages: Optional[List[UsageType]] = Field(default=None, description="多用途 OR 过滤（优先级高于 usage）")
    scene: Optional[str] = Field(default=None, max_length=64, description="按业务场景筛选；匹配 scenes 为空或包含该场景的节点")
    node_types: Optional[List[BusinessNodeType]] = Field(default=None, description="限定业务节点类型")
    min_level: Optional[int] = Field(default=None, strict=True, ge=0, le=100, description="最小图层级（顶点为0）")
    max_level: Optional[int] = Field(default=None, strict=True, ge=0, le=100, description="最大图层级（顶点为0）")
    top_k: int = Field(default=40, strict=True, ge=1, le=MAX_SEARCH_TOP_K)
    include_linked: bool = True
    if_none_match_version: Optional[str] = Field(default=None, max_length=128, description="客户端缓存版本号；命中时返回 not_modified=true")


class OntologyNodeMeta(BaseModel):
    node_id: str
    ontology_id: str
    client: str
    product: str
    app: str
    node_type: NodeType
    node_key: str
    name: str
    alias_name: List[str]
    description: str
    usages: List[str]
    scenes: List[str]
    parent_node_ids: List[str]
    hierarchy_level: int
    content_hash: str
    status: OntologyStatus
    audit_status: AuditStatus
    revision: int
    create_time: str
    update_time: str
    del_flag: int


class OntologyNodeFull(OntologyNodeMeta):
    data_json: Dict[str, Any]


class OntologyNodeListItem(OntologyNodeMeta):
    data_json: Optional[Dict[str, Any]] = Field(default=None, description="节点正文；仅 include_document=true 时返回")


class NodeDetailResponse(_Success):
    node: OntologyNodeFull


class NodeListResponse(_Success):
    total: int
    page: int
    page_size: int
    items: List[OntologyNodeListItem]


class NodeAuditResponse(_Success):
    nodes: List[OntologyNodeMeta]


class NodeDeleteResponse(_Success):
    deleted: bool = True
    node: OntologyNodeMeta


class LinkedNodeSummary(BaseModel):
    node_id: str
    node_type: str
    name: str
    summary: str


class SearchedOntologyNode(BaseModel):
    node_id: str
    ontology_id: str
    node_type: BusinessNodeType
    node_key: str
    name: str
    aliases: List[str]
    strong_aliases: List[str]
    description: str
    definition: str
    usages: List[str]
    retrievable: bool
    scenes: List[str]
    parent_node_ids: List[str]
    hierarchy_level: int
    revision: int
    content_hash: str
    score: float
    match_source: str
    linked: Optional[List[LinkedNodeSummary]] = None


class SearchNodesResponse(_Success):
    scope: Literal["app_client_product", "app_client", "client_product", "client", "industry", "global", "none"]
    fallback: bool
    ontology_id: Optional[str] = None
    bundle_version: Optional[str] = None
    not_modified: bool = False
    total_candidates: int
    request: OntologyScope
    items: List[SearchedOntologyNode]
