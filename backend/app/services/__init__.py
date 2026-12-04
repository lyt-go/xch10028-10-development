"""领域服务注册表：通用资源路由按模块 key 分派到独立业务服务。"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.services.site_register import SiteRegisterService
from app.services.trench_layout import TrenchLayoutService
from app.services.stratum_record import StratumRecordService
from app.services.artifact_register import ArtifactRegisterService
from app.services.feature_record import FeatureRecordService
from app.services.photography_log import PhotographyLogService
from app.services.drawing_archive import DrawingArchiveService
from app.services.soil_sample_tag import SoilSampleTagService
from app.services.dating_test import DatingTestService
from app.services.restoration_record import RestorationRecordService
from app.services.conservation_env import ConservationEnvService
from app.services.ceramic_typology import CeramicTypologyService
from app.services.daily_journal import DailyJournalService
from app.services.survey_mapping import SurveyMappingService
from app.services.field_report import FieldReportService
from app.services.academic_paper import AcademicPaperService
from app.services.cooperation_team import CooperationTeamService
from app.services.public_outreach import PublicOutreachService
from app.services.proxy_delegation import ProxyDelegationService
from app.services.proxy_acceptance import ProxyAcceptanceService

proxy_delegation_service = ProxyDelegationService()
proxy_acceptance_service = ProxyAcceptanceService()

SERVICES: dict[str, BaseModuleService] = {
    "site_register": SiteRegisterService(),
    "trench_layout": TrenchLayoutService(),
    "stratum_record": StratumRecordService(),
    "artifact_register": ArtifactRegisterService(),
    "feature_record": FeatureRecordService(),
    "photography_log": PhotographyLogService(),
    "drawing_archive": DrawingArchiveService(),
    "soil_sample_tag": SoilSampleTagService(),
    "dating_test": DatingTestService(),
    "restoration_record": RestorationRecordService(),
    "conservation_env": ConservationEnvService(),
    "ceramic_typology": CeramicTypologyService(),
    "daily_journal": DailyJournalService(),
    "survey_mapping": SurveyMappingService(),
    "field_report": FieldReportService(),
    "academic_paper": AcademicPaperService(),
    "cooperation_team": CooperationTeamService(),
    "public_outreach": PublicOutreachService(),
    # 绘图代签：委托凭据 + 共用受理单
    "proxy_delegation": proxy_delegation_service,
    "proxy_acceptance": proxy_acceptance_service,
    # 兼容不同命名习惯的模块 key（共用同一服务与同一份受理单数据）
    "signing_delegation": proxy_delegation_service,
    "drawing_delegation": proxy_delegation_service,
    "proxy_signing_delegation": proxy_delegation_service,
    "delegation": proxy_delegation_service,
    "drawing_proxy_acceptance": proxy_acceptance_service,
    "drawing_sign_acceptance": proxy_acceptance_service,
    "proxy_signing_acceptance": proxy_acceptance_service,
    "signing_acceptance": proxy_acceptance_service,
    "drawing_acceptance": proxy_acceptance_service,
    "proxy_acceptance_form": proxy_acceptance_service,
    "proxy_sign": proxy_acceptance_service,
    "drawing_proxy_sign": proxy_acceptance_service,
    "proxy_signing": proxy_acceptance_service,
    "acceptance_form": proxy_acceptance_service,
    "drawing_sign": proxy_acceptance_service,
}


def service_for(module: str) -> BaseModuleService | None:
    return SERVICES.get(module)
