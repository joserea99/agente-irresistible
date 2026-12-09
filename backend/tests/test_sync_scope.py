"""full_sync must not ingest image assets (they flooded the DB in Dec 2026)."""
import sqlite3
from unittest.mock import MagicMock

from app.services import sync_service, brandfolder_service, rag_service, media_service


def _asset(asset_id, mimetype):
    return {"id": asset_id, "name": asset_id, "updated_at": "t1", "description": "d",
            "attachments": [{"mimetype": mimetype, "url": "http://x/" + asset_id}]}


def test_full_sync_skips_images(tmp_path, monkeypatch):
    db = str(tmp_path / "t.db")
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE research_sessions (id TEXT, user_id TEXT, query TEXT, status TEXT)")
    conn.execute("CREATE TABLE research_assets (id INTEGER PRIMARY KEY, session_id TEXT, asset_id TEXT, "
                 "name TEXT, type TEXT, url TEXT, status TEXT, bf_updated_at TEXT)")
    conn.commit(); conn.close()
    monkeypatch.setattr(sync_service, "DB_PATH", db)
    monkeypatch.setattr(sync_service, "SYNC_WRITE_INTERVAL", 0.0)
    monkeypatch.setattr(sync_service, "_sync_running", False)

    assets = [_asset("photo1", "image/jpeg"), _asset("photo2", "image/png")]
    bf = MagicMock()
    bf.get_brandfolders.return_value = [{"id": "bf1", "attributes": {"name": "lib"}}]
    bf.get_assets.return_value = assets
    bf._last_total_count = len(assets)
    bf.extract_asset_info.side_effect = lambda a: a
    rag = MagicMock()
    monkeypatch.setattr(brandfolder_service, "BrandfolderAPI", lambda: bf)
    monkeypatch.setattr(rag_service, "RAGManager", lambda: rag)
    monkeypatch.setattr(media_service, "MediaService", lambda: MagicMock())

    sync_service.full_sync()

    rag.document_exists.assert_not_called()
    rag.delete_document.assert_not_called()
    conn = sqlite3.connect(db)
    assert conn.execute("SELECT COUNT(*) FROM research_assets").fetchone()[0] == 0
    assert conn.execute("SELECT skipped FROM sync_log").fetchone()[0] == 2


def test_full_sync_only_allowed_brandfolders(tmp_path, monkeypatch):
    db = str(tmp_path / "t.db")
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE research_sessions (id TEXT, user_id TEXT, query TEXT, status TEXT)")
    conn.commit(); conn.close()
    monkeypatch.setattr(sync_service, "DB_PATH", db)
    monkeypatch.setattr(sync_service, "_sync_running", False)

    bf = MagicMock()
    bf.get_brandfolders.return_value = [
        {"id": "icn", "type": "brandfolders", "attributes": {"name": "Irresistible Church Network"}},
        {"id": "npm", "type": "brandfolders", "attributes": {"name": "North Point Ministries"}},
        {"id": "col", "type": "collections", "attributes": {"name": "*All ICN Assets"}},
    ]
    bf.get_assets.return_value = []
    bf._last_total_count = 0
    monkeypatch.setattr(brandfolder_service, "BrandfolderAPI", lambda: bf)
    monkeypatch.setattr(rag_service, "RAGManager", lambda: MagicMock())
    monkeypatch.setattr(media_service, "MediaService", lambda: MagicMock())

    sync_service.full_sync()

    fetched = [c.kwargs["brandfolder_id"] for c in bf.get_assets.call_args_list]
    assert fetched == ["icn", "col"]
