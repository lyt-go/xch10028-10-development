"""绘图代签受理单服务。

受理单是「绘图归档请求」与「合作团队委托回查」共用的唯一凭据载体：

* 送图归档请求经权限核验后签发受理号（旧、新班共用同一受理号），
  按团队 + 遗址 + 图类匹配当前有效委托；
* 受理时快照委托编号、接收人、接收班次、图件版本与原件清单，
  委托到期后这些历史字段原样保留；
* 迟到签名执行签署权限核验（当前有效委托 或 受理时有效之原委托），
  一张受理单/一张原件只记录一个有效归档签名；
* 签名完成后回写 drawing_archive 对应图纸为已归档，并生成归档回执号。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.proxy_common import (
    ACCEPTANCE_STATUS_ARCHIVED,
    ACCEPTANCE_STATUS_ACCEPTED,
    current_as_of,
    delegation_active,
    find_delegation,
    handover_materials,
    norm,
    now_text,
    pick,
    split_signers,
    verify_signer,
)
from app.store import store


class ProxyAcceptanceService(BaseModuleService):
    MODULE = "proxy_acceptance"
    ENTITY = "绘图代签受理单"
    LIST_FIELDS = [
        "受理号", "团队编号", "团队名称", "绘图编号",
        "遗址编号", "遗址名称", "图类", "委托编号",
        "接收人", "接收班次", "交件人", "交件版本",
        "原件清单", "原件状态", "受理时间", "交接状态",
        "归档签名人", "签名班次", "签名时间", "签名凭据委托编号",
        "归档回执号", "备注说明",
    ]
    REQUIRED_FIELDS = ["受理号", "团队编号", "绘图编号", "遗址编号", "图类"]
    STATUS_ORDER = ["已受理", "已签名", "已归档"]
    ACTION_RULES = {
        "换班交接": "已受理",
        "班次交接": "已受理",
        "办理交接": "已受理",
        "迟到签名": ACCEPTANCE_STATUS_ARCHIVED,
        "办理迟到签名": ACCEPTANCE_STATUS_ARCHIVED,
        "代签归档": ACCEPTANCE_STATUS_ARCHIVED,
        "签署归档": ACCEPTANCE_STATUS_ARCHIVED,
        "归档签名": ACCEPTANCE_STATUS_ARCHIVED,
    }
    NEGATIVE_ACTIONS = []
    LINK_FIELD = "绘图编号"
    LINK_TARGET = "drawing_archive"
    LINK_TARGET_FIELD = "绘图编号"
    CROSS_CHECK = []

    # ------------------------------------------------------------------
    # 查询 / 回查
    # ------------------------------------------------------------------

    def find_by_accept_no(self, accept_no: Any) -> dict[str, Any] | None:
        target = norm(accept_no)
        if not target:
            return None
        for row in store.rows(self.MODULE):
            if norm(row.get("受理号")) == target:
                return row
        return None

    def find_for_drawing(self, drawing_code: Any, site_code: Any = "") -> dict[str, Any] | None:
        """按绘图编号（必要时加遗址编号消歧）找未终结的受理单。"""
        draw = norm(drawing_code)
        site = norm(site_code)
        candidates = [
            row for row in store.rows(self.MODULE)
            if norm(row.get("绘图编号")) == draw
        ]
        if site:
            scoped = [row for row in candidates if norm(row.get("遗址编号")) == site]
            if scoped:
                candidates = scoped
        active = [row for row in candidates if row.get("status") != ACCEPTANCE_STATUS_ARCHIVED]
        return (active or candidates or [None])[0] if candidates else None

    def dossier(self, accept_no: str, as_of: str | None = None) -> dict[str, Any] | None:
        form = self.find_by_accept_no(accept_no)
        if form is None:
            return None
        return self.build_dossier(form, as_of)

    def build_dossier(self, form: dict[str, Any], as_of: str | None = None) -> dict[str, Any]:
        """组装受理单回查视图：单据 + 两层签署权限 + 交接材料。"""
        asof = current_as_of(as_of)
        team, site, dtype = form.get("团队编号"), form.get("遗址编号"), form.get("图类")

        from app.services.proxy_common import (
            current_eligible_signers,
            pinned_case_signers,
        )

        current_signers = current_eligible_signers(team, site, dtype, asof)
        pinned_signers = pinned_case_signers(form)
        pinned = find_delegation(form.get("委托编号"))
        return {
            "ok": True,
            "acceptance": form,
            "受理号": form.get("受理号"),
            "基准日": asof.isoformat(),
            "scope": {"团队编号": norm(team), "遗址编号": norm(site), "图类": norm(dtype)},
            "permission": {
                # 签署时点实际仍具备权限的人（旧、新班凭同一受理号均可查）
                "current_eligible_signers": current_signers,
                "current_signer_names": [item["签名人"] for item in current_signers],
                # 受理时快照原委托的授权人（历史凭据，到期不抹去）
                "pinned_case_signers": pinned_signers,
                "pinned_delegation": pinned,
                "pinned_expired": bool(
                    pinned is not None
                    and not delegation_active(pinned, asof)
                ),
                "can_sign_now": bool(current_signers) or any(
                    item.get("受理时有效") for item in pinned_signers
                ),
            },
            "handover_materials": handover_materials(form),
            "single_signature": {
                "已有签名": bool(form.get("归档签名人")),
                "归档签名人": form.get("归档签名人", ""),
                "签名时间": form.get("签名时间", ""),
                "签名凭据委托编号": form.get("签名凭据委托编号", ""),
                "归档回执号": form.get("归档回执号", ""),
            },
        }

    def permission_lookup(self, query: dict[str, Any]) -> dict[str, Any]:
        """按受理号，或按 团队/遗址/图类（也可用绘图编号+遗址）回查签署权限。"""
        as_of = pick(query, "as_of", "基准日")
        accept_no = pick(query, "受理号", "accept_no", "acceptNo")
        if accept_no:
            form = self.find_by_accept_no(accept_no)
            if form is None:
                return {"ok": False, "message": f"受理号 {accept_no} 不存在"}
            dossier = self.build_dossier(form, as_of)
            result = {"ok": True, "mode": "accept_no", **dossier}
            signer = pick(query, "签名人", "signer")
            if signer:
                result["signer_check"] = verify_signer(form, signer, as_of)
            return result

        team = pick(query, "团队编号", "team_code", "team")
        site = pick(query, "遗址编号", "site_code", "site")
        dtype = pick(query, "图类", "绘图类型", "drawing_type", "type")
        drawing = pick(query, "绘图编号", "drawing_code", "drawing")
        if drawing and not dtype:
            draw_rows = [
                r for r in store.rows("drawing_archive")
                if norm(r.get("绘图编号")) == norm(drawing)
            ]
            if site:
                draw_rows = [r for r in draw_rows if norm(r.get("遗址编号")) == norm(site)] or draw_rows
            if len(draw_rows) == 1:
                dtype = draw_rows[0].get("绘图类型")
                site = site or draw_rows[0].get("遗址编号")
        if not (team and site and dtype):
            return {
                "ok": False,
                "message": "回查权限需要提供受理号，或同时提供团队编号、遗址编号、图类（绘图编号可替代图类定位）",
            }
        asof = current_as_of(as_of)
        from app.services.proxy_common import current_eligible_signers
        signers = current_eligible_signers(team, site, dtype, asof)
        result = {
            "ok": True,
            "mode": "scope",
            "基准日": asof.isoformat(),
            "scope": {"团队编号": norm(team), "遗址编号": norm(site), "图类": norm(dtype)},
            "current_eligible_signers": signers,
            "current_signer_names": [item["签名人"] for item in signers],
            "delegations": [
                d for d in store.rows("proxy_delegation")
                if norm(d.get("团队编号")) == norm(team)
                and norm(d.get("遗址编号")) == norm(site)
                and norm(d.get("图类")) == norm(dtype)
            ],
        }
        signer = pick(query, "签名人", "signer")
        if signer:
            pseudo_form = {
                "团队编号": team, "遗址编号": site, "图类": dtype,
                "委托编号": "", "受理时间": "",
            }
            # 无受理单时只承认当前有效委托（新图独立核委托的路径）。
            check = verify_signer(pseudo_form, signer, as_of)
            check["credential_source"] = check["credential_source"] or ""
            if check["authorized"] and check["credential_source"] != "current_valid":
                check["authorized"] = False
                check["credential_source"] = ""
                check["reasons"] = ["新图尚未受理，只能凭签署时点当前有效的委托核验，受理快照凭据不适用"]
            result["signer_check"] = check
        return result

    def team_lookup(self, team_code: str, as_of: str | None = None) -> dict[str, Any]:
        """合作团队的委托回查：团队档案 + 其全部委托 + 受理单 + 当前有权签名人。"""
        code = norm(team_code)
        teams = [
            r for r in store.rows("cooperation_team")
            if code in norm(r.get("团队编号")) or code in norm(r.get("团队名称"))
        ]
        delegations = [
            d for d in store.rows("proxy_delegation")
            if code in norm(d.get("团队编号")) or code in norm(d.get("团队名称"))
        ]
        acceptances = [
            a for a in store.rows(self.MODULE)
            if code in norm(a.get("团队编号")) or code in norm(a.get("团队名称"))
        ]
        asof = current_as_of(as_of)
        delegations_view = []
        all_signers: list[dict[str, Any]] = []
        for d in delegations:
            item = dict(d)
            item["当前有效"] = delegation_active(d, asof)
            entries = [
                e for e in self._entries_of(d, asof)
            ]
            item["授权签署人"] = entries
            delegations_view.append(item)
            all_signers.extend(e for e in entries if e["当前有效"])
        seen: set[str] = set()
        unique_signers = []
        for entry in all_signers:
            if entry["签名人"] in seen:
                continue
            seen.add(entry["签名人"])
            unique_signers.append(entry)
        return {
            "ok": True,
            "team_code": code,
            "teams": teams,
            "delegations": delegations_view,
            "acceptances": [self.build_dossier(a, as_of) for a in acceptances],
            "current_signers": unique_signers,
            "shared_accept_no_note": "旧、新班凭同一受理号可在 /api/drawing-proxy/acceptance/{受理号} 回查权限",
        }

    @staticmethod
    def _entries_of(delegation: dict[str, Any], asof) -> list[dict[str, Any]]:
        from app.services.proxy_common import delegation_signer_entries
        return delegation_signer_entries(delegation, asof)

    # ------------------------------------------------------------------
    # 送图归档 → 签发受理单
    # ------------------------------------------------------------------

    def submit_archival_request(self, data: dict[str, Any]) -> dict[str, Any]:
        """绘图归档请求入口：核验有效委托后签发/幂等返回受理单。"""
        as_of = pick(data, "as_of", "基准日")
        asof = current_as_of(as_of)
        team = norm(pick(data, "team_code", "团队编号", "team"))
        drawing = norm(pick(data, "drawing_code", "绘图编号", "drawing"))
        site = norm(pick(data, "site_code", "遗址编号", "site"))
        dtype = norm(pick(data, "drawing_type", "图类", "绘图类型", "type"))
        delegation_no = norm(pick(data, "delegation_no", "委托编号"))
        receiver = norm(pick(data, "receiver", "接收人")) or "档案值班窗口"
        shift = norm(pick(data, "shift", "接收班次", "值班班次")) or "当前值班班"
        handed_by = norm(pick(data, "handed_by", "交件人", "绘图员"))
        version = norm(pick(data, "version", "交件版本", "图件版本"))
        originals = norm(pick(data, "originals", "原件清单", "原件")) or "原件一套（清单随单）"
        originals_status = norm(pick(data, "originals_status", "原件状态")) or "原件齐套"
        remark = norm(pick(data, "remark", "备注说明"))
        operator = norm(pick(data, "operator", "经办人"))

        if not team or not drawing:
            return {"ok": False, "message": "送图归档请求缺少团队编号或绘图编号，无法签发受理单"}

        # 从绘图档案补全/消歧遗址与图类。
        draw_rows = [
            r for r in store.rows("drawing_archive")
            if norm(r.get("绘图编号")) == drawing
        ]
        if site:
            site_rows = [r for r in draw_rows if norm(r.get("遗址编号")) == site]
            if site_rows:
                draw_rows = site_rows
        if not dtype and draw_rows:
            dtype = norm(draw_rows[0].get("绘图类型"))
        if not site and draw_rows:
            site = norm(draw_rows[0].get("遗址编号"))
        if not site or not dtype:
            return {
                "ok": False,
                "message": "未能确定图纸所属遗址与图类：请在请求中提供遗址编号与图类（邻遗址存在同编号图纸时必须指定遗址编号）",
            }

        # 幂等：同一团队/图纸/遗址/图类已有未终结受理单，直接回传同一受理号。
        existing = self._find_scope_form(team, site, dtype, drawing)
        if existing is not None:
            if existing.get("status") == ACCEPTANCE_STATUS_ARCHIVED:
                return {
                    "ok": False,
                    "message": f"图纸 {drawing}（遗址 {site} / 图类 {dtype}）已有完成归档的受理单 "
                               f"{existing.get('受理号')} 与唯一签名「{existing.get('归档签名人')}」，不能重复送档",
                    "acceptance": existing,
                }
            dossier = self.build_dossier(existing, as_of)
            return {
                "ok": True,
                "already_accepted": True,
                "message": f"该图已有受理单 {existing.get('受理号')}（{existing.get('status')}），"
                           "旧、新班共用此受理号，无需重复签发",
                "acceptance": existing,
                "dossier": dossier,
            }

        # 委托核验：显式指定时必须范围匹配且当前有效；未指定时自动匹配当前有效委托。
        delegation = None
        if delegation_no:
            delegation = find_delegation(delegation_no)
            if delegation is None:
                return {"ok": False, "message": f"委托编号 {delegation_no} 不存在，不能签发受理单"}
            if not self._scope_match(delegation, team, site, dtype):
                return {
                    "ok": False,
                    "message": f"委托 {delegation_no} 的范围为遗址 {delegation.get('遗址编号')} / "
                               f"图类 {delegation.get('图类')}，与请求范围（遗址 {site} / 图类 {dtype}）不一致；"
                               "只有委托中的遗址和图类可以领取此签名",
                }
            if not delegation_active(delegation, asof):
                return {
                    "ok": False,
                    "message": f"委托 {delegation_no} 已于 {delegation.get('到期日期')} 到期"
                               f"（状态 {delegation.get('status')}）；到期委托不能被用于从未受理的新申请",
                    "rejected_delegation": delegation,
                }
        else:
            active = [
                d for d in store.rows("proxy_delegation")
                if self._scope_match(d, team, site, dtype) and delegation_active(d, asof)
            ]
            if not active:
                same_scope = [
                    d for d in store.rows("proxy_delegation")
                    if self._scope_match(d, team, site, dtype)
                ]
                detail = ""
                if same_scope:
                    d = same_scope[0]
                    detail = f"同范围委托 {d.get('委托编号')} 已到期（到期日 {d.get('到期日期')}，状态 {d.get('status')}）"
                else:
                    others = [
                        f"{d.get('委托编号')}→遗址{d.get('遗址编号')}/图类{d.get('图类')}"
                        for d in store.rows("proxy_delegation")
                        if norm(d.get("团队编号")) == team
                    ]
                    detail = "该团队没有覆盖此遗址+图类的委托" + (f"；其现有委托范围：{'；'.join(others)}" if others else "")
                return {
                    "ok": False,
                    "message": f"新申请缺少签署时点有效的委托凭据：遗址 {site} / 图类 {dtype}。{detail}。"
                               "请先办理有效委托，再为新图签发受理单（到期委托不得用于从未受理的新申请）",
                }
            delegation = active[0]

        team_name = norm(delegation.get("团队名称")) or self._team_name(team)
        site_name = norm(delegation.get("遗址名称")) or self._site_name(site)
        accept_no = self._generate_accept_no(team, drawing, site)

        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            # 事务内再次幂等检查，避免并发重复签发。
            race = self._find_scope_form(team, site, dtype, drawing, rows=rows)
            if race is not None:
                return {
                    "ok": True,
                    "already_accepted": True,
                    "message": f"受理单 {race.get('受理号')} 已存在，共用同一受理号",
                    "acceptance": race,
                    "dossier": self.build_dossier(race, as_of),
                }
            entry_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
            entry = {
                "id": entry_id,
                "受理号": accept_no,
                "团队编号": team,
                "团队名称": team_name,
                "绘图编号": drawing,
                "遗址编号": site,
                "遗址名称": site_name,
                "图类": dtype,
                "委托编号": delegation.get("委托编号", ""),
                "委托快照": {
                    "委托编号": delegation.get("委托编号", ""),
                    "被授权签署人": split_signers(delegation.get("被授权签署人")),
                    "值班班次": delegation.get("值班班次", ""),
                    "生效日期": delegation.get("生效日期", ""),
                    "到期日期": delegation.get("到期日期", ""),
                    "受理时状态": delegation.get("status", ""),
                    "受理时有效": True,
                },
                "接收人": receiver,
                "接收班次": shift,
                "交件人": handed_by,
                "交件版本": version or f"{drawing}-原件版本未标注",
                "原件清单": originals,
                "原件状态": originals_status,
                "受理时间": now_text(),
                "受理班次": shift,
                "值班变更": "",
                "交接状态": "待交接",
                "交接记录": [],
                "归档签名人": "",
                "签名班次": "",
                "签名时间": "",
                "签名凭据委托编号": "",
                "签名凭据来源": "",
                "归档回执号": "",
                "回执时间": "",
                "经办人": operator,
                "备注说明": remark or f"按遗址 {site} 及图类 {dtype} 签发的绘图代签受理单",
                "status": ACCEPTANCE_STATUS_ACCEPTED,
                "pending": True,
                "abnormal": False,
            }
            rows.append(entry)
        return {
            "ok": True,
            "already_accepted": False,
            "message": f"绘图归档请求已受理：受理号 {accept_no}（{team}｜{site}｜{dtype}），"
                       f"接收人 {receiver}，图件版本「{entry['交件版本']}」已留存",
            "acceptance": entry,
            "dossier": self.build_dossier(entry, as_of),
        }

    # ------------------------------------------------------------------
    # 迟到签名（唯一归档签名）
    # ------------------------------------------------------------------

    def sign_by_no(self, accept_no: str, signer: Any, shift: str | None = None,
                   as_of: str | None = None, remark: str | None = None) -> dict[str, Any]:
        form = self.find_by_accept_no(accept_no)
        if form is None:
            return {"ok": False, "message": f"受理号 {accept_no} 不存在"}
        return self._sign_form(form, signer, shift, as_of, remark)

    def _sign_form(self, form: dict[str, Any], signer: Any, shift: str | None,
                   as_of: str | None, remark: str | None) -> dict[str, Any]:
        name = norm(signer)
        with store.edit(self.MODULE):
            locked = store.find(self.MODULE, form["id"]) or form
            ok, message, info = self._apply_signature(locked, name, shift, as_of, remark)
            if not ok:
                return {"ok": False, "message": message, "signer_check": info}
            signed = dict(locked)
        # 事务提交后再回写绘图档案（顺序事务，避免跨模块写锁嵌套）。
        drawing_ids = self._sync_drawing_archive(signed)
        return {
            "ok": True,
            "message": message,
            "acceptance": signed,
            "signer_check": info,
            "synced_drawing_ids": drawing_ids,
            "dossier": self.build_dossier(signed, as_of),
        }

    def _apply_signature(self, entry: dict[str, Any], name: str, shift: str | None,
                         as_of: str | None, remark: str | None) -> tuple[bool, str, dict[str, Any]]:
        """在受理单写事务内执行核验与唯一签名落账；失败时不修改任何字段。"""
        accept_no = entry.get("受理号", "")
        if not name:
            return False, "办理迟到签名必须提供签名人（请先按受理号回查实际具备签署权限的人员）", {}
        if entry.get("归档签名人") or entry.get("status") == ACCEPTANCE_STATUS_ARCHIVED:
            return (
                False,
                f"受理单 {accept_no} 对应的原件已有有效归档签名「{entry.get('归档签名人')}」"
                f"（{entry.get('签名时间')}）；一张原件最终只允许一个有效归档签名",
                {},
            )
        check = verify_signer(entry, name, as_of)
        if not check.get("authorized"):
            reasons = "；".join(check.get("reasons") or ["权限核验未通过"])
            return False, f"签名人「{name}」对受理单 {accept_no} 的代签权限核验未通过：{reasons}", check
        credential = check.get("credential") or {}
        signed_at = now_text()
        receipt_no = f"HZ-{entry.get('绘图编号', 'DRAW')}-{entry['id']:03d}"
        entry["归档签名人"] = name
        entry["签名班次"] = norm(shift) or credential.get("值班班次") or entry.get("接收班次", "")
        entry["签名时间"] = signed_at
        entry["签名凭据委托编号"] = credential.get("委托编号", entry.get("委托编号", ""))
        entry["签名凭据来源"] = check.get("credential_source", "")
        entry["归档回执号"] = receipt_no
        entry["回执时间"] = signed_at
        entry["status"] = ACCEPTANCE_STATUS_ARCHIVED
        entry["pending"] = False
        entry["abnormal"] = False
        if remark:
            entry["签名备注"] = remark
        source_label = "当前有效委托" if check.get("credential_source") == "current_valid" else "受理时快照委托"
        message = (
            f"受理单 {accept_no} 迟到签名核验通过：{name} 凭{source_label}"
            f"（{entry['签名凭据委托编号']}）完成该原件唯一有效归档签名，归档回执 {receipt_no} 已生成"
        )
        return True, message, check

    def record_handover(self, accept_no: str, payload: dict[str, Any]) -> dict[str, Any]:
        form = self.find_by_accept_no(accept_no)
        if form is None:
            return {"ok": False, "message": f"受理号 {accept_no} 不存在"}
        from_person = norm(pick(payload, "from", "交出人", "旧班交接人", "operator"))
        to_person = norm(pick(payload, "to", "接收人", "新班接收人", "receiver"))
        new_shift = norm(pick(payload, "shift", "新班次", "接班班次"))
        note = norm(pick(payload, "remark", "备注"))
        event = {
            "时间": now_text(),
            "类型": "换班交接",
            "交出人": from_person,
            "接收人": to_person,
            "新班次": new_shift,
            "备注": note,
        }
        with store.edit(self.MODULE):
            locked = store.find(self.MODULE, form["id"]) or form
            records = locked.setdefault("交接记录", [])
            if not isinstance(records, list):
                records = []
                locked["交接记录"] = records
            records.append(event)
            locked["交接状态"] = "已交接" if to_person else "交接记录已登记"
            if new_shift:
                locked["值班变更"] = f"{new_shift} 于 {event['时间']} 接班"
            if to_person:
                locked["接班接收人"] = to_person
            return {"ok": True, "message": f"受理单 {accept_no} 的换班交接已登记，交接材料清单已随单留存",
                    "acceptance": locked, "handover_materials": handover_materials(locked)}

    # ------------------------------------------------------------------
    # 通用动作入口（供 /api/{module}/{id}/actions 使用）
    # ------------------------------------------------------------------

    def run_action(self, entry_id: int, action: str, payload: Any = None):
        raw_action = action.strip()
        signer = getattr(payload, "signer", None) if payload is not None else None
        operator = getattr(payload, "operator", None) if payload is not None else None
        shift = getattr(payload, "shift", None) if payload is not None else None
        as_of = getattr(payload, "as_of", None) if payload is not None else None
        remark = getattr(payload, "remark", None) if payload is not None else None

        with store.edit(self.MODULE):
            entry = store.find(self.MODULE, entry_id)
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"

            if raw_action in ("换班交接", "班次交接", "办理交接"):
                event = {
                    "时间": now_text(), "类型": "换班交接",
                    "交出人": norm(operator) or norm(entry.get("接收人")),
                    "接收人": norm(signer) or norm(operator),
                    "新班次": norm(shift), "备注": norm(remark),
                }
                records = entry.setdefault("交接记录", [])
                if not isinstance(records, list):
                    records = []
                    entry["交接记录"] = records
                records.append(event)
                entry["交接状态"] = "已交接"
                if shift:
                    entry["值班变更"] = f"{shift} 于 {event['时间']} 接班"
                return entry, f"受理单 {entry.get('受理号', entry_id)} 已登记换班交接"

            if raw_action in ("迟到签名", "办理迟到签名", "代签归档", "签署归档", "归档签名"):
                name = norm(signer)
                if not name and remark and norm(remark) in self._known_signer_names(entry):
                    name = norm(remark)
                ok, message, _info = self._apply_signature(entry, name, shift, as_of, remark)
                if not ok:
                    return None, message
                signed_id = entry["id"]
                signed_snapshot = dict(entry)
            else:
                target = self.ACTION_RULES.get(raw_action)
                if target is None:
                    return None, f"动作「{raw_action}」不属于{self.MODULE}可执行范围"
                entry["status"] = target
                entry["pending"] = target not in ("已确认", self.STATUS_ORDER[-1])
                entry["abnormal"] = raw_action in self.NEGATIVE_ACTIONS
                return entry, f"{self.ENTITY}已{raw_action}"

        # 签名事务已提交，回写绘图档案。
        if raw_action in ("迟到签名", "办理迟到签名", "代签归档", "签署归档", "归档签名"):
            self._sync_drawing_archive(signed_snapshot)
        return entry, message

    # ------------------------------------------------------------------
    # 内部辅助
    # ------------------------------------------------------------------

    @staticmethod
    def _scope_match(delegation: dict[str, Any], team: str, site: str, dtype: str) -> bool:
        from app.services.proxy_common import scope_matches
        return scope_matches(delegation, team, site, dtype)

    def _find_scope_form(self, team: str, site: str, dtype: str, drawing: str,
                          rows: list[dict[str, Any]] | None = None) -> dict[str, Any] | None:
        rows = rows if rows is not None else store.rows(self.MODULE)
        for row in rows:
            if (
                norm(row.get("团队编号")) == team
                and norm(row.get("遗址编号")) == site
                and norm(row.get("图类")) == dtype
                and norm(row.get("绘图编号")) == drawing
            ):
                return row
        return None

    @staticmethod
    def _generate_accept_no(team: str, drawing: str, site: str) -> str:
        base = f"SL-{team}-{drawing}"
        rows = store.rows("proxy_acceptance")
        existing = {norm(r.get("受理号")) for r in rows}
        if base not in existing:
            return base
        candidate = f"{base}-{site}"
        if candidate not in existing:
            return candidate
        seq = 2
        while f"{candidate}-{seq}" in existing:
            seq += 1
        return f"{candidate}-{seq}"

    @staticmethod
    def _team_name(team_code: str) -> str:
        for row in store.rows("cooperation_team"):
            if norm(row.get("团队编号")) == team_code or team_code in norm(row.get("团队名称")):
                return norm(row.get("团队名称"))
        return team_code

    @staticmethod
    def _site_name(site_code: str) -> str:
        for row in store.rows("site_register"):
            if norm(row.get("遗址编号")) == site_code:
                return norm(row.get("遗址名称"))
        for row in store.rows("proxy_delegation"):
            if norm(row.get("遗址编号")) == site_code:
                return norm(row.get("遗址名称"))
        return site_code

    @staticmethod
    def _known_signer_names(form: dict[str, Any]) -> set[str]:
        names: set[str] = set()
        pinned = find_delegation(form.get("委托编号"))
        if pinned:
            names.update(split_signers(pinned.get("被授权签署人")))
        snapshot = form.get("委托快照")
        if isinstance(snapshot, dict):
            names.update(split_signers(snapshot.get("被授权签署人")))
        from app.services.proxy_common import current_eligible_signers
        for entry in current_eligible_signers(
            form.get("团队编号"), form.get("遗址编号"), form.get("图类"), current_as_of()
        ):
            names.add(entry["签名人"])
        return names

    def _sync_drawing_archive(self, form: dict[str, Any]) -> list[int]:
        """签名落账后把对应原件图纸推进到已归档，并挂回受理/签名凭据。"""
        drawing = norm(form.get("绘图编号"))
        site = norm(form.get("遗址编号"))
        updated_ids: list[int] = []
        with store.edit("drawing_archive"):
            rows = store.rows("drawing_archive")
            for row in rows:
                if norm(row.get("绘图编号")) != drawing:
                    continue
                row_site = norm(row.get("遗址编号"))
                if site and row_site and row_site != site:
                    continue
                row["status"] = "已归档"
                row["pending"] = False
                row["abnormal"] = False
                row["代签受理号"] = form.get("受理号", "")
                row["归档签名人"] = form.get("归档签名人", "")
                row["签名凭据委托编号"] = form.get("签名凭据委托编号", "")
                row["归档时间"] = form.get("签名时间", now_text())
                row["归档回执号"] = form.get("归档回执号", "")
                updated_ids.append(int(row.get("id", 0)))
        return updated_ids
