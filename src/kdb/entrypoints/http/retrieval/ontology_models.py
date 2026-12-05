"""HTTP shapes for complete ontology resources; row controls stay outside data_json."""
from typing import Annotated, Any, Dict, List, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field

from kdb.retrieval.ontology.schema import DEFAULT_AUDIT_STATUS, DEFAULT_STATUS, SCOPE_CODE_PATTERN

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
