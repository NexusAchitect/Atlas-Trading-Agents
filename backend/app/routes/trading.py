from fastapi import APIRouter

from app.routes.agents import router as agents_router
from app.routes.audit import router as audit_router
from app.routes.catalog import router as catalog_router
from app.routes.dashboard import router as dashboard_router
from app.routes.orders import router as orders_router
from app.routes.profile import router as profile_router
from app.routes.profile_questionnaire import router as profile_questionnaire_router
from app.routes.risk import router as risk_router

router = APIRouter()
for item in (
    catalog_router,
    profile_router,
    profile_questionnaire_router,
    agents_router,
    orders_router,
    risk_router,
    dashboard_router,
    audit_router,
):
    router.include_router(item)
