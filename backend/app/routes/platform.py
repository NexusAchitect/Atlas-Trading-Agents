from fastapi import APIRouter

from app.routes.approvals import router as approvals_router
from app.routes.brokers import router as brokers_router
from app.routes.capital import router as capital_router
from app.routes.market import router as market_router
from app.routes.memory import router as memory_router
from app.routes.operation import router as operation_router
from app.routes.portfolio import router as portfolio_router
from app.routes.research import router as research_router

router = APIRouter()
for item in (
    market_router,
    research_router,
    memory_router,
    brokers_router,
    approvals_router,
    portfolio_router,
    operation_router,
    capital_router,
):
    router.include_router(item)
