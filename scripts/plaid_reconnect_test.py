"""Run with python -m scripts.plaid_reconnect_test. Synthetic accounts only."""
import os
import tempfile
from unittest.mock import patch

def main():
    with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, {
        "DATA_DIR": root, "FLASK_SECRET": "synthetic", "PLAID_CLIENT_ID": "test",
        "PLAID_SECRET": "test",
    }, clear=True):
        from core.db import init_db, get_connection
        from core.crypto import encrypt_token
        from web import create_app
        from web.routes.plaid import _sync_entity, sync_warning_count
        from core.plaid_client import create_update_token

        init_db("personal")
        db = get_connection("personal")
        db.execute("INSERT INTO plaid_items(item_id,access_token,cursor,created_at,institution_name) "
                   "VALUES('one',?,'original','2026-01-01','Test Bank')", (encrypt_token("private"),))
        db.execute("INSERT INTO plaid_accounts(item_id, account_id, enabled) VALUES('one','a',1)")
        db.commit()
        app = create_app()
        client = app.test_client()
        assert client.get("/plaid/").status_code == 200
        with client.session_transaction() as session:
            token = session["_csrf_token"]
        form = {"item_id": "one", "_csrf_token": token}
        assert client.post("/plaid/reconnect", data={"item_id": "one"}).status_code == 403
        assert sync_warning_count("personal") == 1
        error = RuntimeError("private")
        error.body = '{"error_code":"NO_ACCOUNTS"}'
        with patch("core.plaid_client.get_transactions", side_effect=error):
            assert _sync_entity("personal")["errors"]
        assert "No accounts available" in client.get("/plaid/").text
        with patch("core.plaid_client._get_client") as sdk:
            sdk.return_value.link_token_create.return_value.link_token = "temporary"
            client.set_cookie("entity", "BFM")
            assert client.post("/plaid/reconnect", data=form).status_code == 404
            sdk.assert_not_called()
            client.set_cookie("entity", "Personal")
            response = client.post("/plaid/reconnect", data=form)
            assert response.json == {"link_token": "temporary"}
            assert response.cache_control.no_store
            req = sdk.return_value.link_token_create.call_args.args[0].to_dict()
            assert req["access_token"] == "private" and req["update"]["account_selection_enabled"]
            assert "products" not in req
            create_update_token("test", "private", False)
            assert "update" not in sdk.return_value.link_token_create.call_args.args[0].to_dict()
        with patch("core.plaid_client.get_accounts", return_value=[{"account_id": "other"}]), \
                patch("core.plaid_client.get_transactions") as feed:
            assert _sync_entity("personal", "one")["errors"]
            feed.assert_not_called()
            assert db.execute("SELECT cursor FROM plaid_items").fetchone()[0] == "original"
        with patch("core.plaid_client.get_accounts", return_value=[{"account_id": "a"}]), \
                patch("core.plaid_client.get_transactions", return_value={
                    "added": [], "modified": [], "removed": [], "next_cursor": "next",
                }) as feed:
            assert not _sync_entity("personal", "one")["errors"]
            feed.assert_called_once_with("private", cursor="original")
        assert sync_warning_count("personal") == 0
        assert "Sync current" in client.get("/plaid/").text
        assert [tuple(r) for r in db.execute("SELECT item_id,cursor FROM plaid_items")] == [("one","next")]
        db.close()
        print("Plaid reconnect checks passed")

if __name__ == "__main__":
    main()
