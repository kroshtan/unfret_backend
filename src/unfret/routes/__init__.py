from fastapi import APIRouter

from unfret.routes.admin import router as admin_router
from unfret.routes.analyze import router as analyze_router
from unfret.routes.android import router as android_router
from unfret.routes.check import router as check_router
from unfret.routes.credits import router as credits_router
from unfret.routes.extension import router as extension_router
from unfret.routes.images import router as images_router
from unfret.routes.internal import router as internal_router
from unfret.routes.keys import router as keys_router
from unfret.routes.labels import router as labels_router
from unfret.routes.live import admin as live_admin_router
from unfret.routes.live import router as live_router
from unfret.routes.oauth import router as oauth_router
from unfret.routes.objections import router as objections_router
from unfret.routes.pages import router as pages_router
from unfret.routes.probes import router as probes_router
from unfret.routes.reports import router as reports_router
from unfret.routes.session import router as session_router
from unfret.routes.shares import pages as share_pages
from unfret.routes.shares import router as shares_router
from unfret.routes.test_shop import router as test_shop_router

router = APIRouter()
router.include_router(session_router)
router.include_router(keys_router)
router.include_router(oauth_router)
router.include_router(credits_router)
router.include_router(analyze_router)
router.include_router(reports_router)
router.include_router(labels_router)
router.include_router(check_router)
router.include_router(probes_router)
router.include_router(pages_router)
router.include_router(test_shop_router)
router.include_router(shares_router)
router.include_router(share_pages)
router.include_router(objections_router)
router.include_router(extension_router)
router.include_router(android_router)
router.include_router(images_router)
router.include_router(admin_router)
router.include_router(live_router)
router.include_router(live_admin_router)
# Not in the public OpenAPI document: its own snapshot (tests/snapshots/internal-openapi.json).
router.include_router(internal_router, include_in_schema=False)

__all__ = ["router"]
