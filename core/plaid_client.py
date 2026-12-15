"""Plaid SDK wrapper — reads credentials from environment variables."""
from __future__ import annotations

import os
from datetime import datetime, timedelta

import plaid
from plaid.api import plaid_api
from plaid.model.link_token_create_request import LinkTokenCreateRequest
from plaid.model.link_token_create_request_user import LinkTokenCreateRequestUser
from plaid.model.item_public_token_exchange_request import ItemPublicTokenExchangeRequest
from plaid.model.transactions_sync_request import TransactionsSyncRequest
from plaid.model.accounts_get_request import AccountsGetRequest
from plaid.model.country_code import CountryCode
from plaid.model.products import Products
from plaid.model.item_remove_request import ItemRemoveRequest
from plaid.model.liabilities_get_request import LiabilitiesGetRequest
from plaid.model.link_token_create_request_statements import LinkTokenCreateRequestStatements


def _get_env():
    """Map PLAID_ENV string to Plaid API environment."""
    env = os.environ.get("PLAID_ENV", "sandbox").lower()
    env_map = {
        "sandbox": plaid.Environment.Sandbox,
        "production": plaid.Environment.Production,
    }
    if env not in env_map:
        raise ValueError(f"Invalid PLAID_ENV={env!r}. Must be 'sandbox' or 'production'.")
    return env_map[env]


def _get_client() -> plaid_api.PlaidApi:
    """Build and return a PlaidApi client from env vars."""
    client_id = os.environ.get("PLAID_CLIENT_ID", "")
    secret = os.environ.get("PLAID_SECRET", "")
    if not client_id or not secret:
        raise RuntimeError(
            "PLAID_CLIENT_ID and PLAID_SECRET environment variables are required."
        )
    config = plaid.Configuration(
        host=_get_env(),
        api_key={"clientId": client_id, "secret": secret},
    )
    return plaid_api.PlaidApi(plaid.ApiClient(config))


def create_link_token(user_id: str = "expense-tracker-user") -> str:
    """Create a Plaid Link token for the frontend. Returns the link_token string."""
    client = _get_client()
    req = LinkTokenCreateRequest(
        user=LinkTokenCreateRequestUser(client_user_id=user_id),
        client_name="The Ledger",
        products=[Products("transactions")],
        optional_products=[Products("liabilities")],
        country_codes=[CountryCode("US")],
        language="en",
    )
    resp = client.link_token_create(req)
    return resp.link_token


def create_update_token(user_id: str, access_token: str, select_accounts: bool) -> str:
    """Repair the existing Item without creating a second connection."""
    from plaid.model.link_token_create_request_update import LinkTokenCreateRequestUpdate

    options = {}
    if select_accounts:
        options["update"] = LinkTokenCreateRequestUpdate(account_selection_enabled=True)
    request = LinkTokenCreateRequest(
        user=LinkTokenCreateRequestUser(client_user_id=user_id),
        client_name="The Ledger",
        access_token=access_token,
        country_codes=[CountryCode("US")],
        language="en",
        **options,
    )
    return _get_client().link_token_create(request).link_token


def exchange_public_token(public_token: str) -> dict:
    """Exchange a public token for an access token. Returns {access_token, item_id}."""
    client = _get_client()
    req = ItemPublicTokenExchangeRequest(public_token=public_token)
    resp = client.item_public_token_exchange(req)
    return {"access_token": resp.access_token, "item_id": resp.item_id}


def get_accounts(access_token: str) -> list[dict]:
    """Fetch accounts for an item. Returns list of account dicts with balances."""
    client = _get_client()
    req = AccountsGetRequest(access_token=access_token)
    resp = client.accounts_get(req)
    return [
        {
            "account_id": a.account_id,
            "name": a.name,
            "mask": a.mask,
            "type": str(a.type),
            "subtype": str(a.subtype) if a.subtype else None,
            "balance_current": float(a.balances.current) if a.balances.current is not None else None,
            "balance_available": float(a.balances.available) if a.balances.available is not None else None,
            "balance_limit": float(a.balances.limit) if a.balances.limit is not None else None,
        }
        for a in resp.accounts
    ]


def get_transactions(access_token: str, cursor: str | None = None) -> dict:
    """
    Fetch transactions using the sync endpoint (incremental).

    Returns {added: [...], modified: [...], removed: [...], next_cursor: str, has_more: bool}.
    Each transaction dict has: transaction_id, date, amount, name, merchant_name, account_id.
    """
    client = _get_client()
    all_added = []
    all_modified = []
    all_removed = []
    has_more = True

    while has_more:
        kwargs = {"access_token": access_token}
        if cursor:
            kwargs["cursor"] = cursor
        req = TransactionsSyncRequest(**kwargs)
        resp = client.transactions_sync(req)

        for t in resp.added:
            all_added.append({
                "plaid_transaction_id": t.transaction_id,
                "date": str(t.date),
                "amount": float(t.amount),
                "name": t.name,
                "merchant_name": t.merchant_name,
                "account_id": t.account_id,
            })
        for t in resp.modified:
            all_modified.append({
                "plaid_transaction_id": t.transaction_id,
                "date": str(t.date),
                "amount": float(t.amount),
                "name": t.name,
                "merchant_name": t.merchant_name,
                "account_id": t.account_id,
            })
        for t in resp.removed:
            all_removed.append(t.transaction_id)

        cursor = resp.next_cursor
        has_more = resp.has_more

    return {
        "added": all_added,
        "modified": all_modified,
        "removed": all_removed,
        "next_cursor": cursor,
        "has_more": False,
    }


def get_transactions_by_date(access_token: str, start_date, end_date) -> list[dict]:
    """
    Fetch transactions using the date-range endpoint (non-incremental).

    Does NOT affect the sync cursor — safe for backfill use.
    start_date / end_date should be datetime.date objects.

    Returns list of transaction dicts with:
    plaid_transaction_id, date, amount, name, merchant_name, account_id.
    """
    from plaid.model.transactions_get_request import TransactionsGetRequest
    from plaid.model.transactions_get_request_options import TransactionsGetRequestOptions

    client = _get_client()
    all_txns = []
    offset = 0
    total = None

    while total is None or offset < total:
        opts = TransactionsGetRequestOptions(count=500, offset=offset)
        req = TransactionsGetRequest(
            access_token=access_token,
            start_date=start_date,
            end_date=end_date,
            options=opts,
        )
        resp = client.transactions_get(req)
        total = resp.total_transactions

        for t in resp.transactions:
            all_txns.append({
                "plaid_transaction_id": t.transaction_id,
                "date": str(t.date),
                "amount": float(t.amount),
                "name": t.name,
                "merchant_name": t.merchant_name,
                "account_id": t.account_id,
            })

        offset += len(resp.transactions)
        if not resp.transactions:
            break

    return all_txns


def get_liabilities(access_token: str) -> dict:
    """
    Fetch credit card liabilities for an item.

    Returns dict keyed by Plaid account_id with credit card details:
    {
        "plaid_account_id": {
            "account_id": str,
            "balance": float (current balance),
            "credit_limit": float,
            "next_payment_due_date": str|None (YYYY-MM-DD),
            "minimum_payment_amount": float|None,
            "last_payment_amount": float|None,
            "last_payment_date": str|None,
            "last_statement_balance": float|None,
            "last_statement_issue_date": str|None,
        }
    }

    Returns empty dict if liabilities product is not available.
    """
    client = _get_client()
    req = LiabilitiesGetRequest(access_token=access_token)
    try:
        resp = client.liabilities_get(req)
    except plaid.ApiException:
        # Liabilities product not enabled or not available for this item
        return {}

    result = {}
    credit_cards = resp.liabilities.credit or []
    # Also grab account balances from the response
    account_map = {}
    for acct in resp.accounts:
        account_map[acct.account_id] = acct

    for cc in credit_cards:
        acct = account_map.get(cc.account_id)
        balance = float(acct.balances.current) if acct and acct.balances.current is not None else 0.0
        credit_limit = float(acct.balances.limit) if acct and acct.balances.limit is not None else 0.0

        result[cc.account_id] = {
            "account_id": cc.account_id,
            "balance": balance,
            "credit_limit": credit_limit,
            "next_payment_due_date": str(cc.next_payment_due_date) if cc.next_payment_due_date else None,
            "minimum_payment_amount": float(cc.minimum_payment_amount) if cc.minimum_payment_amount is not None else None,
            "last_payment_amount": float(cc.last_payment_amount) if cc.last_payment_amount is not None else None,
            "last_payment_date": str(cc.last_payment_date) if cc.last_payment_date else None,
            "last_statement_balance": float(cc.last_statement_balance) if cc.last_statement_balance is not None else None,
            "last_statement_issue_date": str(cc.last_statement_issue_date) if cc.last_statement_issue_date else None,
        }

    return result


def remove_item(access_token: str) -> bool:
    """Remove a Plaid item (disconnect). Returns True on success."""
    client = _get_client()
    req = ItemRemoveRequest(access_token=access_token)
    client.item_remove(req)
    return True
