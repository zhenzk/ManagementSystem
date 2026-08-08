# -*- coding: utf-8 -*-
"""业务服务层入口。视图只调用 service，不直接写库逻辑。"""
from app.services import (requirement_service, auth_service, report_service,
                           user_service, visibility, requirement_repo)

__all__ = ["requirement_service", "auth_service", "report_service",
           "user_service", "visibility", "requirement_repo"]
