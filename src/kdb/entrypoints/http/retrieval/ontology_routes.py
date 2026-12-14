"""Eight ontology operations mounted on the existing retrieval application."""
from typing import Annotated, Literal, Optional, Union
import inspect

from fastapi import Depends, Query
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from kdb.retrieval.application import runtime as runtime_state
from kdb.retrieval.ontology import schema
from kdb.retrieval.ontology.errors import OntologyError, ONTOLOGY_BAD_REQUEST
from kdb.retrieval.ontology.node_repository import OntologyNodeRepository
from kdb.retrieval.ontology.node_service import OntologyNodeService
from kdb.retrieval.ontology.repository import OntologyRepository
from kdb.retrieval.ontology.service import OntologyService
from kdb.retrieval.ontology.validation import pydantic_issues

from .ontology_models import (AuditFilter, AuditOntologyNodesRequest, DeleteOntologyNodeRequest,
                              DeleteOntologyRequest, DetailResponse, DocumentResponse,
                              GetOntologyNodeRequest, GetOntologyRequest, InsertOntologyRequest,
                              InsertOntologyResponse, ListResponse, MetaResponse, MutationResponse,
                              NodeAuditResponse, NodeDeleteResponse, NodeDetailResponse, NodeListResponse,
                              NodeType, OntologyErrorBody, OntologyID, OntologyStatus, SearchNodesResponse,
                              SearchOntologyNodesRequest, SelectOntologyRequest, SelectResponse,
                              UpdateOntologyRequest, UpdateOntologyStatusRequest, UpsertOntologyNodeRequest,
                              UsageType)

ScopeQuery = Annotated[Optional[str], Query(max_length=64, pattern=schema.SCOPE_CODE_PATTERN)]
AppQuery = Annotated[Optional[str], Query(max_length=64, pattern=schema.SCOPE_CODE_PATTERN,
                                          description="默认只查客户/公用级(app='')；传具体应用ID只查该APP；传all返回全部")]
OntologyIdQuery = Annotated[Optional[str], Query(pattern=r"^[0-9a-f]{32}$")]


def _get_embedder():
    interface = getattr(runtime_state, "SEARCH_DATA_INTERFACE", None)
    return getattr(interface, "embedding_tools", None) if interface is not None else None


def get_service() -> OntologyService:
    repo = OntologyRepository()
    return OntologyService(repo, node_repo=OntologyNodeRepository(repo._connector, embedder=_get_embedder()))


def get_node_service() -> OntologyNodeService:
    embedder = _get_embedder()
    return OntologyNodeService(OntologyNodeRepository(embedder=embedder), embedder=embedder)


def list_ontology_nodes(client: ScopeQuery = None, product: ScopeQuery = None, app: AppQuery = None,
                        ontology_id: OntologyIdQuery = None, node_type: Optional[NodeType] = None,
                        status: Optional[OntologyStatus] = None,
                        audit_status: Annotated[AuditFilter, Query(description="默认仅审核通过；pending/rejected/all")] = "approved",
                        usage: Optional[UsageType] = None, scene: Optional[str] = None, q: Optional[str] = None,
                        min_level: Annotated[Optional[int], Query(ge=0, le=100)] = None,
                        max_level: Annotated[Optional[int], Query(ge=0, le=100)] = None,
                        include_deleted: bool = False,
                        include_document: Annotated[bool, Query(description="默认不返回正文 data_json；传 true 时每项附带完整 data_json")] = False,
                        page: Annotated[int, Query(description="页码，从1开始")] = 1,
                        page_size: Annotated[int, Query(description="每页条数，1至100")] = schema.DEFAULT_PAGE_SIZE,
                        service: OntologyNodeService = Depends(get_node_service)):
    return service.list_nodes(
        client=client, product=product, app=app, ontology_id=ontology_id, node_type=node_type,
        status=status, audit_status=audit_status, usage=usage, scene=scene, q=q,
        min_level=min_level, max_level=max_level,
        include_deleted=include_deleted, include_document=include_document,
        page=page, page_size=page_size,
    )


def get_ontology_node(body: GetOntologyNodeRequest, include_deleted: bool = False,
                      audit_status: Annotated[AuditFilter, Query(description="默认仅审核通过；pending/rejected/all")] = "approved",
                      service: OntologyNodeService = Depends(get_node_service)):
    return service.get_node(body.node_id, include_deleted=include_deleted, audit_status=audit_status, app=body.app)


def upsert_ontology_node(body: UpsertOntologyNodeRequest,
                         service: OntologyNodeService = Depends(get_node_service)):
    return service.upsert_node(body)


def audit_ontology_nodes(body: AuditOntologyNodesRequest,
                         service: OntologyNodeService = Depends(get_node_service)):
    return service.audit_nodes(body)


def delete_ontology_node(body: DeleteOntologyNodeRequest,
                         service: OntologyNodeService = Depends(get_node_service)):
    return service.delete_node(body.node_id, revision=body.revision, app=body.app, force=body.force)


def search_ontology_nodes(body: SearchOntologyNodesRequest,
                          service: OntologyNodeService = Depends(get_node_service)):
    return service.search_nodes(**body.model_dump())


def insert_ontology(body: InsertOntologyRequest, service: OntologyService = Depends(get_service)):
    return service.insert_ontology(body)


def get_ontology(body: GetOntologyRequest, view: Literal["full", "document", "outline"] = "full",
                 include_deleted: bool = False,
                 audit_status: Annotated[AuditFilter, Query(description="默认仅审核通过；pending/rejected筛选待审/驳回，all查看所有审核状态")] = "approved",
                 service: OntologyService = Depends(get_service)):
    return service.get_ontology(body.ontology_id, view, include_deleted, audit_status, app=body.app)


def list_ontologies(client: ScopeQuery = None, product: ScopeQuery = None, app: AppQuery = None,
                    status: Optional[OntologyStatus] = None,
                    q: Optional[str] = None, deep: Annotated[int, Query(ge=0, le=1)] = 0,
                    include_deleted: bool = False,
                    audit_status: Annotated[AuditFilter, Query(description="默认仅审核通过；all不过滤审核状态，软删筛选独立")] = "approved",
                    page: Annotated[int, Query(description="页码，从1开始，范围由业务服务校验")] = 1,
                    page_size: Annotated[int, Query(description="每页条数，1至100，范围由业务服务校验")] = schema.DEFAULT_PAGE_SIZE,
                    service: OntologyService = Depends(get_service)):
    return service.list_ontologies(client=client, product=product, status=status, q=q.strip() if q else None,
                        deep=bool(deep), include_deleted=include_deleted, page=page, page_size=page_size,
                        audit_status=audit_status, app=app)


def update_ontology(body: UpdateOntologyRequest, service: OntologyService = Depends(get_service)):
    return service.update_ontology(body.ontology_id, body)


def update_ontology_status(body: UpdateOntologyStatusRequest, service: OntologyService = Depends(get_service)):
    return service.update_ontology_status(body.ontology_id, body)


def delete_ontology(body: DeleteOntologyRequest,
                    service: OntologyService = Depends(get_service)):
    return service.delete_ontology(body.ontology_id, body.revision, app=body.app)


def select_ontology(body: SelectOntologyRequest, service: OntologyService = Depends(get_service)):
    return service.select_ontology(**body.model_dump())


def ontology_meta():
    return {"success": True, "message": "", "schema_version": schema.SCHEMA_VERSION,
            "status_values": schema.STATUS_VALUES, "scope_values": schema.SCOPE_VALUES,
            "audit_status_values": schema.AUDIT_STATUS_VALUES,
            "data_types": schema.DATA_TYPES, "item_types": schema.ITEM_TYPES,
            "cardinalities": schema.CARDINALITIES, "severities": schema.SEVERITIES,
            "reserved_fields": schema.RESERVED_FIELD_ORDER,
            "limits": {"max_document_bytes": schema.MAX_DOCUMENT_BYTES, "warn_document_bytes": schema.WARN_DOCUMENT_BYTES,
                       "object_types": schema.MAX_OBJECT_TYPES, "attributes_per_object": schema.MAX_ATTRIBUTES_PER_OBJECT,
                       "relations": schema.MAX_RELATIONS, "value_sets": schema.MAX_VALUE_SETS,
                       "values_per_set": schema.MAX_VALUES_PER_SET, "rules": schema.MAX_RULES,
                       "terms": schema.MAX_TERMS, "alias_per_node": schema.MAX_ALIASES_PER_NODE,
                       "name_chars": 128, "description_chars": 2048, "search_top_k": schema.MAX_SEARCH_TOP_K}}


async def ontology_error_handler(request, exc):
    if "ontology" not in getattr(request.scope.get("route"), "tags", ()):
        handler = getattr(request.app.state, "ontology_previous_error_handler", None)
        if handler is not None:
            result = handler(request, exc)
            return await result if inspect.isawaitable(result) else result
        return JSONResponse(status_code=exc.http_status, content={"detail": exc.message})
    return JSONResponse(status_code=exc.http_status, content=exc.to_body())


async def ontology_request_error_handler(request, exc):
    if "ontology" in getattr(request.scope.get("route"), "tags", ()):
        error = OntologyError(ONTOLOGY_BAD_REQUEST, 400, "请求参数不合法", pydantic_issues(exc.errors()))
        return JSONResponse(status_code=400, content=error.to_body())
    handler = getattr(request.app.state, "ontology_previous_validation_handler", request_validation_exception_handler)
    result = handler(request, exc)
    return await result if inspect.isawaitable(result) else result


def register_ontology_routes(app):
    errors = {status: {"model": OntologyErrorBody} for status in (400, 404, 409, 413, 422, 503, 500)}
    options = {"responses": errors, "tags": ["ontology"]}
    app.get("/ontology_meta", response_model=MetaResponse, **options)(ontology_meta)
    app.post("/select_ontology", response_model=SelectResponse, **options)(select_ontology)
    app.post("/list_ontologies", response_model=ListResponse, **options)(list_ontologies)
    app.post("/insert_ontology", response_model=InsertOntologyResponse, status_code=201,
             response_model_exclude_none=True, **options)(insert_ontology)
    app.post("/get_ontology", response_model=Union[DocumentResponse, DetailResponse], **options)(get_ontology)
    mutation = dict(options, response_model=MutationResponse, response_model_exclude_none=True)
    app.post("/update_ontology", **mutation)(update_ontology)
    app.post("/update_ontology_status", **mutation)(update_ontology_status)
    app.post("/delete_ontology", **mutation)(delete_ontology)
    app.post("/list_ontology_nodes", response_model=NodeListResponse, response_model_exclude_none=True,
             **options)(list_ontology_nodes)
    app.post("/get_ontology_node", response_model=NodeDetailResponse, **options)(get_ontology_node)
    app.post("/upsert_ontology_node", response_model=NodeDetailResponse, **options)(upsert_ontology_node)
    app.post("/audit_ontology_nodes", response_model=NodeAuditResponse, **options)(audit_ontology_nodes)
    app.post("/delete_ontology_node", response_model=NodeDeleteResponse, **options)(delete_ontology_node)
    app.post("/search_ontology_nodes", response_model=SearchNodesResponse, response_model_exclude_none=True,
             **options)(search_ontology_nodes)
    app.state.ontology_previous_validation_handler = app.exception_handlers.get(
        RequestValidationError, request_validation_exception_handler)
    app.state.ontology_previous_error_handler = app.exception_handlers.get(OntologyError)
    app.add_exception_handler(OntologyError, ontology_error_handler)
    app.add_exception_handler(RequestValidationError, ontology_request_error_handler)
