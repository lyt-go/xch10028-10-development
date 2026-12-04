"""绘图代签领域共享内核。

把「委托 — 受理单 — 归档签名」串成一条可回溯的凭据链，落实任务约定：

1. 受理单按「团队 + 遗址 + 图类」锁定委托范围，只有委托中完全匹配的遗址和图类
   才能领取这张图的签名；邻遗址同编号图纸必须走自己的委托。
2. 新受理（从未受理的新申请）只能使用签署时点当前有效的委托；到期、撤销、
   未生效的委托一律不得用于新申请。
3. 受理一旦签发，委托编号、当时接收人、交来的图件版本与原件清单即被快照留存；
   委托到期不抹除这些历史记录。
4. 一张原件对应一张受理单，最终只允许产生一个有效归档签名，重复签署被拒绝。

权限核验区分两层凭据：

* ``current_valid``：签署时点仍在有效期内、范围匹配且签名人在授权名单中的委托，
  代表「实际还有谁具备签署权限」的当前答案（旧班到期后通常由新班有效委托承接）。
* ``acceptance_pinned``：受理单签发时快照的原委托，且该委托在受理当日确实有效。
  它支撑已受理案件的迟到签名追溯；到期本身不抹去受理时的凭据事实，
  但该层凭据不得再用于任何从未受理的新申请。
"""
from __future__ import annotations

import os
import re
from datetime import date, datetime
from typing import Any

from app.store import store

#: 可用环境变量覆盖「业务今天」，便于演练换班/到期场景；默认取系统日期。
TODAY_ENV = "ARCHIVE_TODAY"

#: 委托的终态/失效状态。
DELEGATION_INACTIVE_STATUSES = ("已到期", "已撤销", "已作废", "失效")
DELEGATION_VALID_STATUS = "有效"
DELEGATION_PENDING_STATUS = "待生效"

#: 受理单工作流状态。
ACCEPTANCE_STATUS_ACCEPTED = "已受理"
ACCEPTANCE_STATUS_SIGNED = "已签名"
ACCEPTANCE_STATUS_ARCHIVED = "已归档"
ACCEPTANCE_TERMINAL_STATUSES = ("已归档",)


def current_as_of(as_of: str | date | None = None) -> date:
    """把入参（YYYY-MM-DD 或日期）解析为业务基准日；缺省取环境变量或今天。"""
    if isinstance(as_of, date):
        return as_of
    if as_of:
        text = str(as_of).strip()
        if text:
            parsed = parse_date(text)
            if parsed is not None:
                return parsed
    env_value = os.environ.get(TODAY_ENV)
    if env_value:
        parsed = parse_date(env_value)
        if parsed is not None:
            return parsed
    return date.today()


def parse_date(value: Any) -> date | None:
    """宽容解析日期字符串（支持 YYYY-MM-DD、YYYY/MM/DD、带时间的 ISO 串）。"""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text:
        return None
    head = text.replace("/", "-").replace(".", "-")[:10]
    try:
        return datetime.strptime(head, "%Y-%m-%d").date()
    except ValueError:
        try:
            return datetime.fromisoformat(str(value).strip()).date()
        except ValueError:
            return None


def now_text() -> str:
    """受理/签署时间戳（本地时区，秒级）。"""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def norm(value: Any) -> str:
    """业务编码/名称的归一化：去空白、转字符串。"""
    if value is None:
        return ""
    return str(value).strip()


def split_signers(value: Any) -> list[str]:
    """把「陈代签、周值守」之类的名单拆成去重后的签名人列表。"""
    if isinstance(value, (list, tuple)):
        raw = [str(item).strip() for item in value]
    else:
        raw = re.split(r"[、,，;；/\s]+", str(value or ""))
    signers: list[str] = []
    for name in raw:
        name = name.strip()
        if name and name not in signers:
            signers.append(name)
    return signers


def pick(data: dict[str, Any], *keys: str, default: Any = None) -> Any:
    """从请求体/查询参数中按中英文别名取第一个非空值。"""
    if not isinstance(data, dict):
        return default
    for key in keys:
        if key in data and data[key] not in (None, ""):
            return data[key]
    lowered = {str(k).strip().lower(): v for k, v in data.items()}
    for key in keys:
        value = lowered.get(str(key).strip().lower())
        if value not in (None, ""):
            return value
    return default


def find_by_field(module: str, field: str, value: Any) -> dict[str, Any] | None:
    target = norm(value)
    if not target:
        return None
    for row in store.rows(module):
        if norm(row.get(field)) == target:
            return row
    return None


def find_delegation(delegation_no: Any) -> dict[str, Any] | None:
    return find_by_field("proxy_delegation", "委托编号", delegation_no)


def scope_tuple(team: Any, site: Any, drawing_type: Any) -> tuple[str, str, str]:
    return norm(team), norm(site), norm(drawing_type)


def scope_matches(
    delegation: dict[str, Any],
    team: Any,
    site: Any,
    drawing_type: Any,
) -> bool:
    """委托范围是否与受理/申请的「团队 + 遗址 + 图类」完全一致。"""
    return scope_tuple(
        delegation.get("团队编号"),
        delegation.get("遗址编号"),
        delegation.get("图类"),
    ) == scope_tuple(team, site, drawing_type)


def delegation_active(delegation: dict[str, Any], as_of: date) -> bool:
    """委托在基准日是否处于可授权状态：状态有效且日期窗口覆盖基准日。"""
    status = norm(delegation.get("status")) or norm(delegation.get("委托状态"))
    if status in DELEGATION_INACTIVE_STATUSES:
        return False
    start = parse_date(delegation.get("生效日期"))
    end = parse_date(delegation.get("到期日期"))
    if start is not None and as_of < start:
        return False
    if end is not None and as_of > end:
        return False
    if status == DELEGATION_PENDING_STATUS and start is not None and as_of < start:
        return False
    return True


def active_delegations_for_scope(
    team: Any,
    site: Any,
    drawing_type: Any,
    as_of: date,
) -> list[dict[str, Any]]:
    """返回范围完全匹配且在基准日有效的全部委托（按到期日升序，先到期的优先）。"""
    matched = [
        row
        for row in store.rows("proxy_delegation")
        if scope_matches(row, team, site, drawing_type)
    ]
    active = [row for row in matched if delegation_active(row, as_of)]
    active.sort(key=lambda r: (parse_date(r.get("到期日期")) or date.max, r.get("id", 0)))
    return active


def delegation_signer_entries(
    delegation: dict[str, Any], as_of: date
) -> list[dict[str, Any]]:
    """把一份委托的授权名单展开为带凭据上下文的签署人条目。"""
    active = delegation_active(delegation, as_of)
    return [
        {
            "签名人": name,
            "委托编号": delegation.get("委托编号", ""),
            "团队编号": delegation.get("团队编号", ""),
            "遗址编号": delegation.get("遗址编号", ""),
            "图类": delegation.get("图类", ""),
            "值班班次": delegation.get("值班班次", ""),
            "生效日期": delegation.get("生效日期", ""),
            "到期日期": delegation.get("到期日期", ""),
            "委托状态": delegation.get("status", ""),
            "当前有效": active,
        }
        for name in split_signers(delegation.get("被授权签署人"))
    ]


def current_eligible_signers(
    team: Any,
    site: Any,
    drawing_type: Any,
    as_of: date,
) -> list[dict[str, Any]]:
    """签署时点实际具备签署权限的人（去重，保留首个凭据来源）。"""
    entries: list[dict[str, Any]] = []
    seen: set[str] = set()
    for delegation in active_delegations_for_scope(team, site, drawing_type, as_of):
        for entry in delegation_signer_entries(delegation, as_of):
            name = entry["签名人"]
            if name in seen:
                continue
            seen.add(name)
            entries.append(entry)
    return entries


def pinned_case_signers(acceptance: dict[str, Any]) -> list[dict[str, Any]]:
    """受理单快照原委托的授权名单（历史凭据层，不代表当前仍有效）。

    受理时是否有效以受理单上的委托快照为准——委托在受理后到期/被改状态，
    不能反过来抹除受理当时的凭据事实。
    """
    pinned_no = acceptance.get("委托编号")
    pinned = find_delegation(pinned_no) if norm(pinned_no) else None
    snapshot = acceptance.get("委托快照") if isinstance(acceptance.get("委托快照"), dict) else {}
    accepted_date = parse_date(acceptance.get("受理时间"))
    if snapshot:
        roster = split_signers(snapshot.get("被授权签署人"))
        was_valid = bool(snapshot.get("受理时有效"))
        return [
            {
                "签名人": name,
                "委托编号": snapshot.get("委托编号", norm(pinned_no)),
                "值班班次": snapshot.get("值班班次", ""),
                "生效日期": snapshot.get("生效日期", ""),
                "到期日期": snapshot.get("到期日期", ""),
                "委托状态": snapshot.get("受理时状态", ""),
                "当前有效": False,
                "受理时有效": was_valid,
            }
            for name in roster
        ]
    if pinned is None:
        return []
    entries = delegation_signer_entries(pinned, current_as_of())
    if accepted_date is not None:
        start = parse_date(pinned.get("生效日期"))
        end = parse_date(pinned.get("到期日期"))
        window_ok = (start is None or accepted_date >= start) and (end is None or accepted_date <= end)
        for entry in entries:
            entry["受理时有效"] = window_ok
    return entries


def verify_signer(
    acceptance: dict[str, Any],
    signer: Any,
    as_of: str | date | None = None,
) -> dict[str, Any]:
    """核验某签名人对指定受理单的签署资格。

    返回 ``authorized`` 与命中的凭据层级；未授权时给出可展示的原因。
    """
    asof = current_as_of(as_of)
    name = norm(signer)
    team = acceptance.get("团队编号")
    site = acceptance.get("遗址编号")
    drawing_type = acceptance.get("图类")
    result: dict[str, Any] = {
        "签名人": name,
        "基准日": asof.isoformat(),
        "范围": {"团队编号": norm(team), "遗址编号": norm(site), "图类": norm(drawing_type)},
        "authorized": False,
        "credential_source": "",
        "credential": None,
        "reasons": [],
    }
    if not name:
        result["reasons"].append("未提供签名人，无法核验代签权限")
        return result

    # 第一层：签署时点当前有效的同范围委托。
    for entry in current_eligible_signers(team, site, drawing_type, asof):
        if entry["签名人"] == name:
            delegation = find_delegation(entry["委托编号"])
            result.update(
                authorized=True,
                credential_source="current_valid",
                credential={
                    "委托编号": entry["委托编号"],
                    "值班班次": entry["值班班次"],
                    "到期日期": entry["到期日期"],
                    "委托状态": entry["委托状态"],
                },
            )
            if delegation is not None:
                result["credential"]["委托"] = delegation
            return result

    # 第二层：受理时快照的原委托，且受理当日有效（已受理案件的迟到签名追溯）。
    pinned_no = norm(acceptance.get("委托编号"))
    pinned = find_delegation(pinned_no) if pinned_no else None
    snapshot = acceptance.get("委托快照") if isinstance(acceptance.get("委托快照"), dict) else {}
    pinned_roster: list[str] = []
    pinned_active_at_accept = False
    if snapshot:
        # 快照是受理时点的凭据事实，事后委托到期/改状态不影响该层判定。
        pinned_roster = split_signers(snapshot.get("被授权签署人"))
        if not pinned_roster and pinned is not None:
            pinned_roster = split_signers(pinned.get("被授权签署人"))
        pinned_active_at_accept = bool(snapshot.get("受理时有效"))
        if not pinned_active_at_accept and pinned is not None:
            accepted_date = parse_date(acceptance.get("受理时间")) or asof
            start = parse_date(pinned.get("生效日期"))
            end = parse_date(pinned.get("到期日期"))
            pinned_active_at_accept = (
                (start is None or accepted_date >= start)
                and (end is None or accepted_date <= end)
            )
    elif pinned is not None:
        pinned_roster = split_signers(pinned.get("被授权签署人"))
        accepted_date = parse_date(acceptance.get("受理时间")) or asof
        # 只按日期窗口判断受理当日是否有效；当前状态可能已被事后到期动作改写。
        start = parse_date(pinned.get("生效日期"))
        end = parse_date(pinned.get("到期日期"))
        pinned_active_at_accept = (
            (start is None or accepted_date >= start)
            and (end is None or accepted_date <= end)
        )

    if name in pinned_roster and pinned_active_at_accept:
        result.update(
            authorized=True,
            credential_source="acceptance_pinned",
            credential={
                "委托编号": pinned_no or (snapshot.get("委托编号") if snapshot else ""),
                "值班班次": (snapshot.get("值班班次") if snapshot else "")
                or (pinned.get("值班班次", "") if pinned else ""),
                "到期日期": (snapshot.get("到期日期") if snapshot else "")
                or (pinned.get("到期日期", "") if pinned else ""),
                "委托状态": (snapshot.get("受理时状态") if snapshot else "")
                or (pinned.get("status", "") if pinned else ""),
                "受理时有效": True,
            },
        )
        return result

    # 未命中：组装有业务含义的拒绝原因，覆盖「到期」「跨遗址/图类」「名单外」三类。
    same_scope_all = [
        row
        for row in store.rows("proxy_delegation")
        if scope_matches(row, team, site, drawing_type)
    ]
    for delegation in same_scope_all:
        roster = split_signers(delegation.get("被授权签署人"))
        if name in roster:
            end = delegation.get("到期日期", "")
            status = delegation.get("status", "")
            if not delegation_active(delegation, asof):
                result["reasons"].append(
                    f"签名人「{name}」所属委托 {delegation.get('委托编号')}"
                    f"（{delegation.get('值班班次', '')}）已到期/失效"
                    f"（到期日 {end}，状态 {status}）；到期委托不具备当前签署权限，"
                    "且不能用于从未受理的新申请"
                )
            else:
                result["reasons"].append(
                    f"签名人「{name}」不在委托 {delegation.get('委托编号')} 的授权名单内"
                )
    # 跨范围命中：邻遗址/异图类委托不能领取本单签名。
    for delegation in store.rows("proxy_delegation"):
        if scope_matches(delegation, team, site, drawing_type):
            continue
        if name in split_signers(delegation.get("被授权签署人")):
            result["reasons"].append(
                f"签名人「{name}」的委托 {delegation.get('委托编号')} 范围为"
                f"遗址 {delegation.get('遗址编号')} / 图类 {delegation.get('图类')}，"
                f"与本受理单范围（遗址 {norm(site)} / 图类 {norm(drawing_type)}）不一致；"
                "只有委托中的遗址和图类可以领取此签名，邻遗址同编号图纸须另走自己的委托"
            )
    if not result["reasons"]:
        result["reasons"].append(
            f"签名人「{name}」在遗址 {norm(site)}、图类 {norm(drawing_type)} 的任何有效委托中"
            "均无签署权限"
        )
    return result


def handover_materials(acceptance: dict[str, Any]) -> list[dict[str, Any]]:
    """汇总受理单要求交接的材料与待办（到期不抹除当时接收人与图件版本）。"""
    materials: list[dict[str, Any]] = []
    checklist = norm(acceptance.get("原件清单"))
    if checklist:
        materials.append({"材料": "交来图件原件及清单", "明细": checklist, "状态": norm(acceptance.get("原件状态")) or "已交齐"})
    version = norm(acceptance.get("交件版本"))
    if version:
        materials.append({"材料": "图件版本签条/版本记录", "明细": version, "状态": "随原件封存，委托到期后保留"})
    materials.append({
        "材料": "绘图代签受理单",
        "明细": f"受理号 {acceptance.get('受理号', '')}（旧、新班共用同一受理号）",
        "状态": acceptance.get("status", ""),
    })
    materials.append({
        "材料": "当时委托凭据",
        "明细": f"委托编号 {acceptance.get('委托编号', '')}；受理时接收人 {acceptance.get('接收人', '')}"
                f"（{acceptance.get('接收班次', '')}）",
        "状态": "历史快照留存，委托到期不抹去",
    })
    if not norm(acceptance.get("归档回执号")):
        materials.append({"材料": "归档回执跟踪", "明细": "归档回执尚未返回，需新班跟进回执并回填回执号", "状态": "待回执"})
    records = acceptance.get("交接记录")
    if isinstance(records, list) and records:
        latest = records[-1]
        materials.append({"材料": "班次交接记录", "明细": str(latest), "状态": acceptance.get("交接状态", "已交接")})
    return materials
