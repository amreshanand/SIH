"""Ownership and IDOR protection tests for user notifications."""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from backend.app.models import Notification, User
from tests.conftest import auth_header, create_user_in_db, mint_token


async def _seed_notification(db_session, user: User, title: str = "Alert") -> Notification:
    notif = Notification(
        user_id=user.id,
        notification_type="NEW_ISSUE",
        title=title,
        body="Test alert body",
        read=False,
    )
    db_session.add(notif)
    await db_session.commit()
    await db_session.refresh(notif)
    return notif


@pytest.mark.asyncio
async def test_notification_listing_and_read_own_only(
    client: AsyncClient,
    authority_user: User,
    authority_token: str,
    db_session,
):
    other_user = await create_user_in_db("authority_other", "AUTHORITY")
    own_notif = await _seed_notification(db_session, authority_user, "Own Alert")
    other_notif = await _seed_notification(db_session, other_user, "Other Alert")

    # Unauthenticated requests must be rejected.
    assert (await client.get("/api/notifications")).status_code == 401
    assert (await client.patch(f"/api/notifications/{own_notif.id}/read")).status_code == 401

    # User A sees only their own notification.
    list_res = await client.get("/api/notifications", headers=auth_header(authority_token))
    assert list_res.status_code == 200
    body = list_res.json()
    assert body["total"] == 1
    assert body["notifications"][0]["id"] == str(own_notif.id)

    # User A can mark their own notification as read.
    ok_res = await client.patch(
        f"/api/notifications/{own_notif.id}/read",
        headers=auth_header(authority_token),
    )
    assert ok_res.status_code == 200
    await db_session.refresh(own_notif)
    assert own_notif.read is True

    # User B's notification remains untouched.
    await db_session.refresh(other_notif)
    assert other_notif.read is False


@pytest.mark.asyncio
async def test_notification_idor_cannot_mark_other_users_notification(
    client: AsyncClient,
    authority_user: User,
    authority_token: str,
    db_session,
):
    user_b = await create_user_in_db("notif_owner_b", "VIEWER")
    notif_b = await _seed_notification(db_session, user_b, "Private Alert B")

    # User A attempts to mark User B's notification as read -> 404 (no existence leak), DB unchanged.
    idor_res = await client.patch(
        f"/api/notifications/{notif_b.id}/read",
        headers=auth_header(authority_token),
    )
    assert idor_res.status_code == 404

    await db_session.refresh(notif_b)
    assert notif_b.read is False


@pytest.mark.asyncio
async def test_notification_read_all_scoped_to_current_user(
    client: AsyncClient,
    authority_user: User,
    authority_token: str,
    db_session,
):
    user_b = await create_user_in_db("notif_bulk_b", "AUTHORITY")
    notif_a = await _seed_notification(db_session, authority_user, "Alert A")
    notif_b = await _seed_notification(db_session, user_b, "Alert B")

    res = await client.post("/api/notifications/read-all", headers=auth_header(authority_token))
    assert res.status_code == 200

    await db_session.refresh(notif_a)
    await db_session.refresh(notif_b)
    assert notif_a.read is True
    assert notif_b.read is False

    # User B still sees 1 unread notification.
    token_b = mint_token(user_b.username, user_b.id, user_b.role)
    list_b = await client.get("/api/notifications", headers=auth_header(token_b))
    assert list_b.status_code == 200
    assert list_b.json()["unread"] == 1
