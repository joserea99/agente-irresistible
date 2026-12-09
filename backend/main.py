from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import os
import logging
from dotenv import load_dotenv

load_dotenv()

# --- Logging Setup ---
from app.core.logging import setup_logging, get_logger
setup_logging()
logger = get_logger(__name__)

# --- App Init ---
app = FastAPI(
    title="Irresistible Agent API",
    description="Backend API for the Irresistible Church Agent",
    version="2.1.0"
)

# --- Exception Handlers ---
from app.core.exceptions import register_exception_handlers
register_exception_handlers(app)

# --- CORS from environment ---
from app.core.config import settings

default_origins = [
    "http://localhost:3000",
    "https://web-production-7054f.up.railway.app",
    "https://frontend-production-c8fb.up.railway.app",
    "https://www.irresistibleagent.com",
    "https://irresistibleagent.com",
]

origins = settings.cors_origins if settings.allowed_origins != "http://localhost:3000" else default_origins

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Session-Id", "X-Session-Title"],
)

# --- Rate Limiting ---
try:
    from slowapi import Limiter, _rate_limit_exceeded_handler
    from slowapi.util import get_remote_address
    from slowapi.errors import RateLimitExceeded

    limiter = Limiter(key_func=get_remote_address)
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    logger.info("Rate limiting enabled")
except ImportError:
    logger.warning("slowapi not installed — rate limiting disabled. Run: pip install slowapi")

# --- Routes ---
@app.get("/")
def read_root():
    return {"status": "online", "message": "Irresistible Agent API v2.2 is running"}

@app.get("/health")
def health_check():
    return {"status": "healthy"}

# Include Routers
from app.routers import auth, chat, brandfolder, magic, dojo, knowledge, sync, subscription, mcp, oauth_integration, church

app.include_router(auth.router, prefix="/auth", tags=["Authentication"])
app.include_router(chat.router, prefix="/chat", tags=["Chat"])
app.include_router(brandfolder.router, prefix="/brandfolder", tags=["Brandfolder"])
app.include_router(magic.router, prefix="/magic", tags=["Magic"])
app.include_router(dojo.router, prefix="/dojo", tags=["Dojo"])
app.include_router(knowledge.router, prefix="/knowledge", tags=["Knowledge"])
app.include_router(sync.router, prefix="/sync", tags=["Auto Sync"])
app.include_router(subscription.router, prefix="/subscription", tags=["Subscription"])
app.include_router(mcp.router, prefix="/mcp", tags=["MCP Integrations"])
app.include_router(oauth_integration.router, prefix="/oauth", tags=["OAuth Integrations"])
app.include_router(church.router, prefix="/church", tags=["Church Profile"])

# ---------- MCP Registry Startup ----------
@app.on_event("startup")
async def start_mcp_registry():
    """Initialize MCP tool registry from config."""
    try:
        from app.services.mcp import McpToolRegistry
        from app.routers.mcp import set_registry

        registry = McpToolRegistry()
        registry.initialize()

        # Register Planning Center MCP server (per-user OAuth, always available)
        from app.services.mcp.planning_center_server import PlanningCenterMcpServer
        pc_server = PlanningCenterMcpServer()  # Template instance (no user context yet)
        registry.register_internal_server(pc_server)
        logger.info("Planning Center MCP server registered (OAuth per-user mode).")

        set_registry(registry)
        logger.info("MCP tool registry initialized.")
    except Exception as e:
        logger.warning(f"MCP registry startup failed (non-fatal): {e}")

# ---------- Automatic Scheduler ----------
@app.on_event("startup")
async def start_auto_sync_scheduler():
    """
    Starts the background scheduler that automatically syncs ALL Brandfolder
    content into the agent's memory weekly (Tuesdays 3:00 ET).
    Only activates if a Brandfolder API key is configured.
    """
    # Heal any sync left as 'running' by a crash/restart/redeploy so the admin
    # UI never gets stuck on a ghost "Running" status.
    try:
        from app.services.sync_service import _heal_interrupted_syncs
        _heal_interrupted_syncs()
    except Exception as e:
        logger.warning(f"Sync status heal on startup failed (non-fatal): {e}")

    if not os.environ.get("BRANDFOLDER_API_KEY"):
        logger.info("BRANDFOLDER_API_KEY not set. Auto-sync scheduler disabled.")
        return

    try:
        from apscheduler.schedulers.background import BackgroundScheduler
        from app.services.sync_service import full_sync

        scheduler = BackgroundScheduler(
            job_defaults={"misfire_grace_time": 3600}
        )
        def _sync_if_db_healthy():
            # Un sync sobre una base ya lenta agotó el Disk IO (dic 2026): si una
            # consulta trivial falla o tarda, se salta esta corrida.
            import time
            from app.services.vector_store import vector_store
            t = time.monotonic()
            try:
                vector_store.supabase.table("documents").select("id").limit(1).execute()
            except Exception as e:
                logger.warning(f"Auto-sync skipped: database not responding ({e})")
                return
            if time.monotonic() - t > 3:
                logger.warning("Auto-sync skipped: database is slow")
                return
            full_sync()

        # Hora fija de poco uso (martes 3 a. m. ET) en vez de "7 días desde el
        # último arranque", que caía a cualquier hora y se reiniciaba con cada deploy.
        scheduler.add_job(
            func=_sync_if_db_healthy,
            trigger="cron",
            day_of_week="tue",
            hour=3,
            timezone="America/New_York",
            id="full_library_sync",
            name="Brandfolder Full Library Sync",
            replace_existing=True
        )
        scheduler.start()
        logger.info("Auto-sync scheduler started. Runs Tuesdays 3:00 ET.")
    except Exception as e:
        logger.error(f"Failed to start scheduler: {e}")
