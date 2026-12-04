"""绘图代签委托服务。

委托是代签权限的凭据来源，按「团队 + 遗址 + 图类」限定授权范围，
并带授权签署人名单与有效期。委托状态既可以由动作流转，也可以由日期窗口判定。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.proxy_common import (
    current_as_of,
    find_delegation,
    norm,
    now_text,
    parse_date,
    split_signers,
)
from app.store import store


class ProxyDelegationService(BaseModuleService):
    MODULE = "proxy_delegation"
    ENTITY = "代签委托"
    LIST_FIELDS = [
        "委托编号", "团队编号", "团队名称", "遗址编号", "遗址名称",
        "图类", "被授权签署人", "值班班次", "生效日期", "到期日期",
        "委托凭据", "备注说明",
    ]
    REQUIRED_FIELDS = [
        "委托编号", "团队编号", "遗址编号", "图类",
        "被授权签署人", "生效日期", "到期日期",
    ]
    STATUS_ORDER = ["待生效", "有效", "已到期", "已撤销"]
    ACTION_RULES = {
        "生效委托": "有效",
        "委托生效": "有效",
        "办理到期": "已到期",
        "委托到期": "已到期",
        "到期": "已到期",
        "撤销委托": "已撤销",
        "撤销": "已撤销",
    }
    NEGATIVE_ACTIONS = ["撤销委托", "撤销"]
    LINK_FIELD = "团队编号"
    LINK_TARGET = "cooperation_team"
    LINK_TARGET_FIELD = "团队编号"
    CROSS_CHECK = []

    # ---- 领域查询 -------------------------------------------------

    def list_with_status(self, filters: dict[str, str] | None = None,
                          as_of: str | None = None) -> list[dict[str, Any]]:
        rows, _ = self.list_entries(filters=filters, page=1, size=1_000_000)
        asof = current_as_of(as_of)
        enriched = []
        for row in rows:
            item = dict(row)
            item["当前有效"] = self._is_active(row, asof)
            item["授权签署人名单"] = split_signers(row.get("被授权签署人"))
            enriched.append(item)
        return enriched

    @staticmethod
    def _is_active(row: dict[str, Any], asof) -> bool:
        from app.services.proxy_common import delegation_active
        return delegation_active(row, asof)

    def create_delegation(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        """专用建单：校验编号唯一与日期窗口，按基准日推断初始状态。"""
        required = {
            "委托编号": values.get("委托编号") or values.get("delegation_no"),
            "团队编号": values.get("团队编号") or values.get("team_code"),
            "遗址编号": values.get("遗址编号") or values.get("site_code"),
            "图类": values.get("图类") or values.get("drawing_type"),
            "被授权签署人": values.get("被授权签署人") or values.get("signers"),
            "生效日期": values.get("生效日期") or values.get("valid_from"),
            "到期日期": values.get("到期日期") or values.get("valid_until"),
        }
        missing = [key for key, val in required.items() if not str(val or "").strip()]
        if missing:
            return None, f"缺少必填委托字段：{'、'.join(missing)}"
        no = norm(required["委托编号"])
        asof = current_as_of(values.get("as_of"))
        start = parse_date(required["生效日期"])
        end = parse_date(required["到期日期"])
        if start and end and end < start:
            return None, "委托到期日期不能早于生效日期"
        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            if any(norm(r.get("委托编号")) == no for r in rows):
                return None, f"委托编号 {no} 已存在，不能重复登记"
            entry = {
                "id": max((int(r.get("id", 0)) for r in rows), default=0) + 1,
                "委托编号": no,
                "团队编号": norm(required["团队编号"]),
                "团队名称": norm(values.get("团队名称") or values.get("team_name")),
                "遗址编号": norm(required["遗址编号"]),
                "遗址名称": norm(values.get("遗址名称") or values.get("site_name")),
                "图类": norm(required["图类"]),
                "被授权签署人": "、".join(split_signers(required["被授权签署人"])),
                "值班班次": norm(values.get("值班班次") or values.get("shift")),
                "生效日期": str(required["生效日期"]).strip()[:10],
                "到期日期": str(required["到期日期"]).strip()[:10],
                "委托凭据": norm(values.get("委托凭据") or values.get("credential")) or f"委托书-{no}",
                "备注说明": norm(values.get("备注说明") or values.get("remark")),
            }
            if values.get("status") in self.STATUS_ORDER:
                entry["status"] = values["status"]
            elif start and asof < start:
                entry["status"] = self.STATUS_ORDER[0]  # 待生效
            elif end and asof > end:
                entry["status"] = self.STATUS_ORDER[2]  # 已到期
            else:
                entry["status"] = self.STATUS_ORDER[1]  # 有效
            entry["pending"] = entry["status"] not in ("有效", "已到期", "已撤销")
            entry["abnormal"] = False
            entry["登记时间"] = now_text()
            rows.append(entry)
            return entry, f"代签委托 {no} 已登记（状态：{entry['status']}）"

    def change_status(self, delegation_no: str, action: str,
                      operator: str | None = None, as_of: str | None = None,
                      remark: str | None = None) -> tuple[dict[str, Any] | None, str]:
        """按委托编号执行状态动作（到期/生效/撤销）。"""
        canonical = self.ACTION_RULES.get(action, action)
        with store.edit(self.MODULE):
            entry = find_delegation(delegation_no)
            if entry is None:
                return None, f"代签委托 {delegation_no} 不存在"
            if canonical not in self.STATUS_ORDER:
                return None, f"动作「{action}」不属于代签委托可执行范围"
            entry["status"] = canonical
            entry["pending"] = canonical not in ("有效", "已到期", "已撤销")
            entry["abnormal"] = action in self.NEGATIVE_ACTIONS or canonical == "已撤销"
            entry["最近操作"] = action
            entry["最近操作时间"] = now_text()
            if operator:
                entry["操作人"] = norm(operator)
            if canonical == "已到期":
                entry["实际到期时间"] = current_as_of(as_of).isoformat()
            if remark:
                entry.setdefault("操作备注", remark)
            return entry, f"代签委托 {delegation_no} 已{action}"

    # ---- 通用动作入口（支持扩展载荷中的操作人/基准日） -------------

    def run_action(self, entry_id: int, action: str, payload: Any = None):
        operator = getattr(payload, "operator", None) if payload is not None else None
        as_of = getattr(payload, "as_of", None) if payload is not None else None
        remark = getattr(payload, "remark", None) if payload is not None else None
        with store.edit(self.MODULE):
            entry = store.find(self.MODULE, entry_id)
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            canonical = self.ACTION_RULES.get(action.strip(), action.strip())
            if canonical not in self.STATUS_ORDER:
                return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
            entry["status"] = canonical
            entry["pending"] = canonical not in ("有效", "已到期", "已撤销")
            entry["abnormal"] = action.strip() in self.NEGATIVE_ACTIONS or canonical == "已撤销"
            entry["最近操作"] = action.strip()
            entry["最近操作时间"] = now_text()
            if operator:
                entry["操作人"] = norm(operator)
            if canonical == "已到期":
                entry["实际到期时间"] = current_as_of(as_of).isoformat()
            if remark:
                entry["操作备注"] = remark
            return entry, f"{self.ENTITY}已{action.strip()}"
