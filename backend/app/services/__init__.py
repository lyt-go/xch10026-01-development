"""领域服务注册表：通用资源路由按模块 key 分派到独立业务服务。"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.services.project_register import ProjectRegisterService
from app.services.borehole_record import BoreholeRecordService
from app.services.stratum_layer import StratumLayerService
from app.services.soil_sample import SoilSampleService
from app.services.lab_test import LabTestService
from app.services.in_situ_test import InSituTestService
from app.services.rock_sample import RockSampleService
from app.services.groundwater_obs import GroundwaterObsService
from app.services.drilling_log import DrillingLogService
from app.services.survey_point import SurveyPointService
from app.services.profile_section import ProfileSectionService
from app.services.bearing_capacity import BearingCapacityService
from app.services.seismic_survey import SeismicSurveyService
from app.services.parameter_stat import ParameterStatService
from app.services.survey_report import SurveyReportService
from app.services.quality_check import QualityCheckService
from app.services.equipment_calib import EquipmentCalibService
from app.services.data_archive import DataArchiveService
from app.services.supplement import (
    SupplementOrderService,
    InstrumentCorrectionService,
    RunReleaseService,
    FinalHoleApplicationService,
    FinalHoleReceiptService,
)

supplement_order_service = SupplementOrderService()

SERVICES: dict[str, BaseModuleService] = {
    "project_register": ProjectRegisterService(),
    "borehole_record": BoreholeRecordService(),
    "stratum_layer": StratumLayerService(),
    "soil_sample": SoilSampleService(),
    "lab_test": LabTestService(),
    "in_situ_test": InSituTestService(),
    "rock_sample": RockSampleService(),
    "groundwater_obs": GroundwaterObsService(),
    "drilling_log": DrillingLogService(),
    "survey_point": SurveyPointService(),
    "profile_section": ProfileSectionService(),
    "bearing_capacity": BearingCapacityService(),
    "seismic_survey": SeismicSurveyService(),
    "parameter_stat": ParameterStatService(),
    "survey_report": SurveyReportService(),
    "quality_check": QualityCheckService(),
    "equipment_calib": EquipmentCalibService(),
    "data_archive": DataArchiveService(),
    "supplement_order": supplement_order_service,
    # 同一补录工单领域的别名键，便于按不同命名习惯的脚本/界面访问
    "supplement_work_order": supplement_order_service,
    "makeup_order": supplement_order_service,
    "instrument_correction": InstrumentCorrectionService(),
    "run_release": RunReleaseService(),
    "final_hole_application": FinalHoleApplicationService(),
    "final_hole_receipt": FinalHoleReceiptService(),
}


def service_for(module: str) -> BaseModuleService | None:
    return SERVICES.get(module)
