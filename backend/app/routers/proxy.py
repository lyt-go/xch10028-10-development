"""绘图代签专用接口：受理单（绘图归档请求 + 合作团队委托回查共用）。

所有业务失败沿用系统约定：HTTP 200 + ``{"ok": false, "message": ...}``，
资源不存在的查询返回 404。请求体/查询参数同时接受中英文别名。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request

from app.services import service_for
from app.services.proxy_common import current_as_of, norm, pick
from app.store import store

router = APIRouter(prefix="/api", tags=["绘图代签"])


def _acceptance():
    return service_for("proxy_acceptance")


def _delegation():
    return service_for("proxy_delegation")


async def _json_body(request: Request) -> dict[str, Any]:
    try:
        data = await request.json()
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _query_dict(request: Request) -> dict[str, str]:
    return {key: value for key, value in request.query_params.multi_items()}


# ---------------------------------------------------------------------------
# 场景总览：把 TEAM-420 / DRAW-0420 的演练初始状态一次性暴露出来
# ---------------------------------------------------------------------------

@router.get("/drawing-proxy/scenario")
def scenario_overview() -> dict[str, Any]:
    asof = current_as_of()
    teams = [
        r for r in store.rows("cooperation_team")
        if "TEAM-42" in norm(r.get("团队编号")) or "TEAM-42" in norm(r.get("团队名称"))
    ]
    drawings = [
        r for r in store.rows("drawing_archive")
        if norm(r.get("绘图编号")) in ("DRAW-0420", "DRAW-0421")
    ]
    delegations = _delegation().list_with_status(as_of=asof.isoformat())
    acceptances = _acceptance().list_entries(page=1, size=200)[0]
    return {
        "ok": True,
        "today": asof.isoformat(),
        "description": "TEAM-420 代签 DRAW-0420 已受理；旧委托到期、新旧班权限冲突；"
                       "邻遗址 SITE-0421 同编号 DRAW-0420 另走 TEAM-421 委托；新图 DRAW-0421 独立核验。",
        "teams": teams,
        "drawings": drawings,
        "delegations": delegations,
        "acceptances": acceptances,
        "entry_points": {
            "送图归档签发受理单": "POST /api/drawing-proxy/archival-request",
            "按受理号回查权限": "GET /api/drawing-proxy/acceptance/{受理号}",
            "权限核验": "GET /api/drawing-proxy/permission?受理号=...",
            "迟到签名": "POST /api/drawing-proxy/sign",
            "换班交接": "POST /api/drawing-proxy/acceptance/{受理号}/handover",
            "团队委托回查": "GET /api/drawing-proxy/team/{团队编号}/lookup",
        },
    }


# ---------------------------------------------------------------------------
# 委托管理与回查
# ---------------------------------------------------------------------------

@router.get("/drawing-proxy/delegations")
def list_delegations(request: Request) -> dict[str, Any]:
    q = _query_dict(request)
    as_of = q.get("as_of") or q.get("基准日")
    filters: dict[str, str] = {}
    for out_key, *aliases in [
        ("委托编号", "委托编号", "delegation_no"),
        ("团队编号", "团队编号", "team_code"),
        ("遗址编号", "遗址编号", "site_code"),
        ("图类", "图类", "drawing_type"),
        ("值班班次", "值班班次", "shift"),
    ]:
        value = pick(q, *aliases)
        if value:
            filters[out_key] = str(value)
    items = _delegation().list_with_status(filters=filters, as_of=as_of)
    return {"ok": True, "items": items, "total": len(items), "as_of": current_as_of(as_of).isoformat()}


@router.post("/drawing-proxy/delegations")
async def create_delegation(request: Request) -> dict[str, Any]:
    body = await _json_body(request)
    entry, message = _delegation().create_delegation(body)
    if entry is None:
        return {"ok": False, "message": message}
    return {"ok": True, "message": message, "delegation": entry}


@router.post("/drawing-proxy/delegations/{delegation_no}/expire")
async def expire_delegation(delegation_no: str, request: Request) -> dict[str, Any]:
    body = await _json_body(request)
    entry, message = _delegation().change_status(
        delegation_no, "办理到期",
        operator=pick(body, "operator", "操作人"),
        as_of=pick(body, "as_of", "基准日"),
        remark=pick(body, "remark", "备注"),
    )
    return {"ok": entry is not None, "message": message, "delegation": entry}


@router.post("/drawing-proxy/delegations/{delegation_no}/activate")
async def activate_delegation(delegation_no: str, request: Request) -> dict[str, Any]:
    body = await _json_body(request)
    entry, message = _delegation().change_status(
        delegation_no, "生效委托",
        operator=pick(body, "operator", "操作人"),
        as_of=pick(body, "as_of", "基准日"),
        remark=pick(body, "remark", "备注"),
    )
    return {"ok": entry is not None, "message": message, "delegation": entry}


@router.get("/drawing-proxy/team/{team_code}/lookup")
def team_lookup(team_code: str, as_of: str | None = None) -> dict[str, Any]:
    return _acceptance().team_lookup(team_code, as_of)


# ---------------------------------------------------------------------------
# 权限核验（旧、新班拿同一受理号均可查询）
# ---------------------------------------------------------------------------

@router.get("/drawing-proxy/permission")
def permission(request: Request) -> dict[str, Any]:
    return _acceptance().permission_lookup(_query_dict(request))


# ---------------------------------------------------------------------------
# 受理单：查询 / 归档请求 / 交接 / 签名
# ---------------------------------------------------------------------------

@router.get("/drawing-proxy/acceptances")
def list_acceptances(request: Request) -> dict[str, Any]:
    q = _query_dict(request)
    as_of = q.get("as_of") or q.get("基准日")
    filters: dict[str, str] = {}
    for out_key, *aliases in [
        ("受理号", "受理号", "accept_no"),
        ("团队编号", "团队编号", "team_code"),
        ("绘图编号", "绘图编号", "drawing_code"),
        ("遗址编号", "遗址编号", "site_code"),
        ("图类", "图类", "drawing_type"),
        ("委托编号", "委托编号", "delegation_no"),
        ("接收人", "接收人", "receiver"),
    ]:
        value = pick(q, *aliases)
        if value:
            filters[out_key] = str(value)
    status = q.get("status")
    page = int(q.get("page", "1") or 1)
    size = min(int(q.get("size", "200") or 200), 1000)
    items, total = _acceptance().list_entries(
        filters=filters, status=status, page=page, size=size
    )
    return {"ok": True, "items": items, "total": total, "page": page, "size": size}


@router.get("/drawing-proxy/acceptance/{accept_no}")
def get_acceptance(accept_no: str, as_of: str | None = None) -> dict[str, Any]:
    dossier = _acceptance().dossier(accept_no, as_of)
    if dossier is None:
        raise HTTPException(status_code=404, detail=f"绘图代签受理单 {accept_no} 不存在")
    return dossier


@router.get("/drawing-proxy/by-no/{accept_no}")
def get_acceptance_by_no_alias(accept_no: str, as_of: str | None = None) -> dict[str, Any]:
    return get_acceptance(accept_no, as_of)


@router.post("/drawing-proxy/archival-request")
async def archival_request(request: Request) -> dict[str, Any]:
    body = await _json_body(request)
    return _acceptance().submit_archival_request(body)


@router.post("/drawing-proxy/sign")
async def sign_by_body(request: Request) -> dict[str, Any]:
    body = await _json_body(request)
    accept_no = pick(body, "受理号", "accept_no", "acceptNo")
    signer = pick(body, "签名人", "signer", "signed_by")
    if not accept_no:
        return {"ok": False, "message": "签名请求缺少受理号（受理号 / accept_no）"}
    return _acceptance().sign_by_no(
        norm(accept_no), norm(signer),
        shift=pick(body, "班次", "签名班次", "shift"),
        as_of=pick(body, "as_of", "基准日"),
        remark=pick(body, "remark", "备注"),
    )


@router.post("/drawing-proxy/acceptance/{accept_no}/sign")
async def sign_by_path(accept_no: str, request: Request) -> dict[str, Any]:
    body = await _json_body(request)
    signer = pick(body, "签名人", "signer", "signed_by")
    return _acceptance().sign_by_no(
        accept_no, norm(signer),
        shift=pick(body, "班次", "签名班次", "shift"),
        as_of=pick(body, "as_of", "基准日"),
        remark=pick(body, "remark", "备注"),
    )


@router.post("/drawing-proxy/acceptance/{accept_no}/handover")
async def handover(accept_no: str, request: Request) -> dict[str, Any]:
    body = await _json_body(request)
    return _acceptance().record_handover(accept_no, body)


# ---------------------------------------------------------------------------
# 与通用资源路由同义的短路径（连字符模块名），便于按业务名词直接调用
# ---------------------------------------------------------------------------

@router.get("/proxy-acceptance/by-no/{accept_no}")
def proxy_acceptance_by_no(accept_no: str, as_of: str | None = None) -> dict[str, Any]:
    return get_acceptance(accept_no, as_of)


@router.post("/proxy-acceptance/archival-request")
async def proxy_archival_request(request: Request) -> dict[str, Any]:
    return await archival_request(request)


@router.post("/proxy-acceptance/sign")
async def proxy_sign(request: Request) -> dict[str, Any]:
    return await sign_by_body(request)
