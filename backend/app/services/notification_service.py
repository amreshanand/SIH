from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.models import Notification, User
from backend.app.websocket.manager import ws_manager


async def create_notification(
    user_id: str,
    notification_type: str,
    title: str,
    body: str,
    metadata: dict | None,
    db: AsyncSession,
    *,
    auto_commit: bool = True,
    pending_broadcasts: list[tuple[str, dict]] | None = None,
) -> Notification:
    notif = Notification(
        user_id=uuid.UUID(user_id) if isinstance(user_id, str) else user_id,
        notification_type=notification_type,
        title=title,
        body=body,
        metadata_json=metadata,
    )
    db.add(notif)
    uid_str = str(notif.user_id)
    msg = (
        f"notifications:{uid_str}",
        {
            "type": "notification",
            "id": str(notif.id),
            "user_id": uid_str,
            "title": title,
            "body": body,
            "notification_type": notification_type,
        },
    )
    if auto_commit:
        await db.commit()
        await db.refresh(notif)
        await ws_manager.broadcast(*msg)
    else:
        await db.flush()
        if pending_broadcasts is not None:
            pending_broadcasts.append(msg)
    return notif


async def create_incident_notification(
    issue_id: str,
    issue_type: str,
    severity: str,
    confidence: float,
    latitude: float,
    longitude: float,
    bus_id: str,
    department: str | None,
    db: AsyncSession,
    *,
    auto_commit: bool = True,
    pending_broadcasts: list[tuple[str, dict]] | None = None,
) -> None:
    result = await db.execute(select(User).where(User.role == "AUTHORITY"))
    authorities = result.scalars().all()

    for auth in authorities:
        if department and auth.department and auth.department != department:
            continue
        await create_notification(
            user_id=str(auth.id),
            notification_type="NEW_ISSUE",
            title=f"NEW {severity} ISSUE: {issue_type}",
            body=f"Detected by {bus_id}\nGPS: {latitude:.4f}, {longitude:.4f}\nConfidence: {confidence:.0%}",
            metadata={"issue_id": issue_id, "severity": severity},
            db=db,
            auto_commit=auto_commit,
            pending_broadcasts=pending_broadcasts,
        )
