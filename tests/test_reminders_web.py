from datetime import UTC, date, datetime, timedelta
from urllib.parse import unquote

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.auth import ensure_admin_user
from app.config import settings
from app.db import get_session
from app.factory import create_app
from app.models import Base, Reminder, User
from app.routers import web
from app.security import hash_password
from app.services import reminders

PASSWORD = "secret-pass"


@pytest.fixture
async def engine() -> AsyncEngine:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


@pytest.fixture
async def session_factory(engine):
    return async_sessionmaker(engine, expire_on_commit=False)


@pytest.fixture
async def app(engine, session_factory, monkeypatch):
    monkeypatch.setattr(settings, "admin_password", PASSWORD)

    async def override_get_session():
        async with session_factory() as session:
            yield session

    application = create_app()
    application.dependency_overrides[get_session] = override_get_session
    async with session_factory() as session:
        await ensure_admin_user(session)
    yield application
    application.dependency_overrides.clear()


@pytest.fixture
async def client(app) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


async def _login(client: httpx.AsyncClient) -> httpx.Response:
    response = await client.post(
        "/login", data={"username": "admin", "password": PASSWORD}
    )
    assert response.status_code == 303
    return response


async def _login_as(client: httpx.AsyncClient, username: str, password: str):
    return await client.post(
        "/login", data={"username": username, "password": password}
    )


async def _add_user(session_factory, username: str, password: str) -> User:
    async with session_factory() as session:
        user = User(
            username=username,
            password_hash=hash_password(password),
            role="user",
            is_active=True,
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)
        return user


def _future_weekday(weekdays: set[int]) -> date:
    day = date.today() + timedelta(days=2)  # noqa: DTZ011
    while day.weekday() not in weekdays:
        day += timedelta(days=1)
    return day


def _once_form(title: str = "Позвонить") -> dict[str, str]:
    return {
        "title": title,
        "notes": "важное",
        "start_date": (date.today() + timedelta(days=2)).isoformat(),  # noqa: DTZ011
        "start_time": "10:00",
        "recurrence": "once",
        "is_active": "on",
    }


async def _get_reminder(session_factory, title: str) -> Reminder:
    async with session_factory() as session:
        reminder = await session.scalar(
            select(Reminder).where(Reminder.title == title)
        )
        assert reminder is not None
        return reminder


async def test_reminders_page_requires_auth(client):
    response = await client.get("/reminders")
    assert response.status_code == 303
    assert response.headers["location"] == "/login"


async def test_create_once_reminder(client, session_factory):
    await _login(client)
    response = await client.post("/reminders", data=_once_form())
    assert response.status_code == 303
    assert "Напоминание добавлено" in unquote(response.headers["location"])

    reminder = await _get_reminder(session_factory, "Позвонить")
    async with session_factory() as session:
        admin = await session.scalar(select(User).where(User.username == "admin"))
    assert reminder.owner_id == admin.id
    assert reminders.ensure_utc(reminder.next_at) > datetime.now(UTC)


async def test_create_weekly_reminder(client, session_factory):
    await _login(client)
    days = {0, 2, 4}
    form = {
        "title": "Weekly task",
        "start_date": (date.today() + timedelta(days=1)).isoformat(),  # noqa: DTZ011
        "start_time": "09:00",
        "recurrence": "weekly",
        "weekdays": ["0", "2", "4"],
        "is_active": "on",
    }
    response = await client.post("/reminders", data=form)
    assert response.status_code == 303

    reminder = await _get_reminder(session_factory, "Weekly task")
    assert reminders.ensure_utc(reminder.next_at).weekday() in days


async def test_new_reminder_form_renders_all_fields(client):
    await _login(client)
    response = await client.get("/reminders/new")
    assert response.status_code == 200
    for name in (
        "title",
        "notes",
        "start_date",
        "start_time",
        "recurrence",
        "weekdays",
        "month_day",
        "interval_days",
        "ends_on",
        "is_active",
    ):
        assert f'name="{name}"' in response.text


def _freeze_web_now(monkeypatch, moment: datetime) -> None:
    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            if tz is None:
                return moment.replace(tzinfo=None)
            return moment.astimezone(tz)

    monkeypatch.setattr(web, "datetime", FrozenDateTime)


async def test_new_reminder_form_defaults_to_next_hour(client, monkeypatch):
    monkeypatch.setattr(settings, "tz", "UTC")
    _freeze_web_now(monkeypatch, datetime(2026, 5, 10, 13, 45, tzinfo=UTC))
    await _login(client)
    response = await client.get("/reminders/new")
    assert response.status_code == 200
    assert 'name="start_date" value="2026-05-10"' in response.text
    assert 'name="start_time" value="14:00"' in response.text


async def test_new_reminder_form_defaults_across_midnight(client, monkeypatch):
    monkeypatch.setattr(settings, "tz", "UTC")
    _freeze_web_now(monkeypatch, datetime(2026, 5, 10, 23, 30, tzinfo=UTC))
    await _login(client)
    response = await client.get("/reminders/new")
    assert response.status_code == 200
    assert 'name="start_date" value="2026-05-11"' in response.text
    assert 'name="start_time" value="00:00"' in response.text


async def test_new_reminder_form_uses_configured_timezone(client, monkeypatch):
    monkeypatch.setattr(settings, "tz", "Europe/Moscow")
    _freeze_web_now(monkeypatch, datetime(2026, 5, 10, 10, 45, tzinfo=UTC))
    await _login(client)
    response = await client.get("/reminders/new")
    assert response.status_code == 200
    assert 'name="start_date" value="2026-05-10"' in response.text
    assert 'name="start_time" value="14:00"' in response.text


async def test_create_monthly_reminder(client, session_factory):
    await _login(client)
    form = {
        "title": "Monthly task",
        "start_date": (date.today() + timedelta(days=2)).isoformat(),  # noqa: DTZ011
        "start_time": "09:00",
        "recurrence": "monthly",
        "month_day": "15",
        "is_active": "on",
    }
    response = await client.post("/reminders", data=form)
    assert response.status_code == 303
    reminder = await _get_reminder(session_factory, "Monthly task")
    assert reminder.month_day == 15
    assert reminder.recurrence == "monthly"


async def test_reminders_list_shows_title_and_schedule(client):
    await _login(client)
    days = {0, 2, 4}
    form = {
        "title": "Зарядка",
        "start_date": _future_weekday(days).isoformat(),
        "start_time": "08:00",
        "recurrence": "weekly",
        "weekdays": ["0", "2", "4"],
        "is_active": "on",
    }
    await client.post("/reminders", data=form)
    response = await client.get("/reminders")
    assert response.status_code == 200
    assert "Зарядка" in response.text
    assert "Пн, Ср, Пт" in response.text
    assert 'data-confirm="Удалить напоминание' in response.text


async def test_edit_toggle_delete_reminder(client, session_factory):
    await _login(client)
    form = _once_form("Изменить меня")
    await client.post("/reminders", data=form)
    reminder = await _get_reminder(session_factory, "Изменить меня")

    edit = await client.get(f"/reminders/{reminder.id}/edit")
    assert edit.status_code == 200
    assert 'method="post"' in edit.text

    updated = dict(form)
    updated["title"] = "Новое имя"
    response = await client.post(f"/reminders/{reminder.id}", data=updated)
    assert response.status_code == 303
    assert "Напоминание обновлено" in unquote(response.headers["location"])
    assert (await _get_reminder(session_factory, "Новое имя")).id == reminder.id

    toggled = await client.post(f"/reminders/{reminder.id}/toggle")
    assert toggled.status_code == 303
    assert "Напоминание остановлено" in unquote(toggled.headers["location"])
    async with session_factory() as session:
        stored = await session.get(Reminder, reminder.id)
        assert stored.is_active is False

    deleted = await client.post(f"/reminders/{reminder.id}/delete")
    assert deleted.status_code == 303
    async with session_factory() as session:
        assert await session.get(Reminder, reminder.id) is None


async def test_edit_title_keeps_existing_next_at(client, session_factory):
    """Changing only the title must not postpone an already advanced reminder."""
    await _login(client)
    form = _once_form("Сохранить дату")
    await client.post("/reminders", data=form)
    reminder = await _get_reminder(session_factory, "Сохранить дату")
    shifted = datetime.now(UTC) + timedelta(days=9)
    async with session_factory() as session:
        stored = await session.get(Reminder, reminder.id)
        stored.next_at = shifted
        await session.commit()

    updated = dict(form)
    updated["title"] = "Дата сохранена"
    response = await client.post(f"/reminders/{reminder.id}", data=updated)
    assert response.status_code == 303

    async with session_factory() as session:
        stored = await session.get(Reminder, reminder.id)
        assert reminders.ensure_utc(stored.next_at) == shifted


async def test_create_with_unreachable_ends_on_is_rejected(client, session_factory):
    await _login(client)
    start = date.today() + timedelta(days=2)  # noqa: DTZ011
    later_weekday = (start.weekday() + 1) % 7
    form = {
        "title": "Недостижимое",
        "start_date": start.isoformat(),
        "start_time": "09:00",
        "recurrence": "weekly",
        "weekdays": [str(later_weekday)],
        "ends_on": start.isoformat(),
        "is_active": "on",
    }
    response = await client.post("/reminders", data=form)
    assert response.status_code == 303
    location = unquote(response.headers["location"])
    assert "/reminders/new?error=" in location
    assert "Нет будущих срабатываний" in location

    async with session_factory() as session:
        stored = await session.scalar(
            select(Reminder).where(Reminder.title == "Недостижимое")
        )
        assert stored is None


async def test_edit_title_of_past_once_keeps_next_at(
    client, session_factory, monkeypatch
):
    monkeypatch.setattr(settings, "tz", "UTC")
    await _login(client)
    past = (datetime.now(UTC) - timedelta(days=2)).replace(
        hour=10, minute=0, second=0, microsecond=0
    )
    async with session_factory() as session:
        admin = await session.scalar(select(User).where(User.username == "admin"))
        reminder = Reminder(
            owner_id=admin.id,
            title="Прошедшее",
            start_at=past,
            next_at=past,
            recurrence="once",
            is_active=False,
        )
        session.add(reminder)
        await session.commit()
        reminder_id = reminder.id

    form = {
        "title": "Прошедшее изменено",
        "notes": "только текст",
        "start_date": past.date().isoformat(),
        "start_time": "10:00",
        "recurrence": "once",
    }
    response = await client.post(f"/reminders/{reminder_id}", data=form)
    assert response.status_code == 303
    assert "Напоминание обновлено" in unquote(response.headers["location"])

    async with session_factory() as session:
        stored = await session.get(Reminder, reminder_id)
        assert stored.title == "Прошедшее изменено"
        assert stored.notes == "только текст"
        assert reminders.ensure_utc(stored.next_at) == past


async def test_toggle_completed_once_reports_finished(client, session_factory):
    await _login(client)
    past = datetime.now(UTC) - timedelta(days=2)
    async with session_factory() as session:
        admin = await session.scalar(select(User).where(User.username == "admin"))
        reminder = Reminder(
            owner_id=admin.id,
            title="Завершённое",
            start_at=past,
            next_at=past,
            recurrence="once",
            is_active=False,
        )
        session.add(reminder)
        await session.commit()
        reminder_id = reminder.id

    response = await client.post(f"/reminders/{reminder_id}/toggle")
    assert response.status_code == 303
    assert "завершено" in unquote(response.headers["location"])
    async with session_factory() as session:
        stored = await session.get(Reminder, reminder_id)
        assert stored.is_active is False


async def test_reactivating_completed_once_stays_inactive(
    client, session_factory, monkeypatch
):
    monkeypatch.setattr(settings, "tz", "UTC")
    await _login(client)
    past = (datetime.now(UTC) - timedelta(days=2)).replace(
        hour=10, minute=0, second=0, microsecond=0
    )
    async with session_factory() as session:
        admin = await session.scalar(select(User).where(User.username == "admin"))
        reminder = Reminder(
            owner_id=admin.id,
            title="Реактивация",
            start_at=past,
            next_at=past,
            recurrence="once",
            is_active=False,
        )
        session.add(reminder)
        await session.commit()
        reminder_id = reminder.id

    form = {
        "title": "Реактивация",
        "start_date": past.date().isoformat(),
        "start_time": "10:00",
        "recurrence": "once",
        "is_active": "on",
    }
    response = await client.post(f"/reminders/{reminder_id}", data=form)
    assert response.status_code == 303
    assert "завершено" in unquote(response.headers["location"])
    async with session_factory() as session:
        stored = await session.get(Reminder, reminder_id)
        assert stored.is_active is False


async def test_isolation_hides_and_blocks_foreign_reminder(client, session_factory):
    alice = await _add_user(session_factory, "alice", "alice-pass")
    async with session_factory() as session:
        admin = await session.scalar(select(User).where(User.username == "admin"))
        reminder = Reminder(
            owner_id=admin.id,
            title="admin-secret",
            start_at=datetime.now(UTC) + timedelta(days=1),
            next_at=datetime.now(UTC) + timedelta(days=1),
            recurrence="once",
        )
        session.add(reminder)
        await session.commit()
        reminder_id = reminder.id

    await _login_as(client, "alice", "alice-pass")
    listing = await client.get("/reminders")
    assert "admin-secret" not in listing.text

    assert (await client.get(f"/reminders/{reminder_id}/edit")).status_code == 404
    assert (
        await client.post(f"/reminders/{reminder_id}", data=_once_form())
    ).status_code == 404
    assert (await client.post(f"/reminders/{reminder_id}/toggle")).status_code == 404
    assert (await client.post(f"/reminders/{reminder_id}/delete")).status_code == 404

    async with session_factory() as session:
        stored = await session.get(Reminder, reminder_id)
        assert stored is not None
        assert stored.owner_id == admin.id
        assert alice.id != admin.id


async def _add_archived(
    session_factory,
    owner_id: int,
    title: str = "Архивное",
    **overrides,
) -> int:
    now = datetime.now(UTC)
    payload = {
        "owner_id": owner_id,
        "title": title,
        "notes": "Архивные заметки",
        "start_at": now - timedelta(days=10),
        "next_at": now - timedelta(days=10),
        "recurrence": "once",
        "is_active": False,
        "archived_at": now,
    }
    payload.update(overrides)
    async with session_factory() as session:
        reminder = Reminder(**payload)
        session.add(reminder)
        await session.commit()
        return reminder.id


async def test_reminders_list_hides_archived_and_links_archive(
    client, session_factory
):
    await _login(client)
    await client.post("/reminders", data=_once_form("Активное"))
    async with session_factory() as session:
        admin = await session.scalar(select(User).where(User.username == "admin"))
    archived_id = await _add_archived(
        session_factory, admin.id, "Архивное-секрет"
    )

    page = await client.get("/reminders")
    assert page.status_code == 200
    assert "Активное" in page.text
    assert "Архивное-секрет" not in page.text
    assert 'href="/reminders/archive"' in page.text
    assert "Архив (1)" in page.text

    archive = await client.get("/reminders/archive")
    assert archive.status_code == 200
    assert "Архив напоминаний" in archive.text
    assert "Архивное-секрет" in archive.text
    assert "Архивные заметки" in archive.text
    assert f'href="/reminders/{archived_id}/copy"' in archive.text
    assert 'name="next" value="archive"' in archive.text
    assert "нельзя отменить" in archive.text


async def test_archive_delete_redirects_to_archive(client, session_factory):
    await _login(client)
    async with session_factory() as session:
        admin = await session.scalar(select(User).where(User.username == "admin"))
    archived_id = await _add_archived(session_factory, admin.id, "Удалить из архива")

    response = await client.post(
        f"/reminders/{archived_id}/delete", data={"next": "archive"}
    )
    assert response.status_code == 303
    assert response.headers["location"].startswith("/reminders/archive?msg=")
    async with session_factory() as session:
        assert await session.get(Reminder, archived_id) is None

    empty = await client.get("/reminders/archive")
    assert "В архиве пока нет напоминаний" in empty.text


async def test_copy_reminder_form_prefills_and_creates_copy(
    client, session_factory, monkeypatch
):
    monkeypatch.setattr(settings, "tz", "UTC")
    _freeze_web_now(monkeypatch, datetime(2026, 5, 10, 10, 0, tzinfo=UTC))
    await _login(client)
    async with session_factory() as session:
        admin = await session.scalar(select(User).where(User.username == "admin"))
    reminder_id = await _add_archived(
        session_factory,
        admin.id,
        "Копировать меня",
        notes="заметки копии",
        start_at=datetime(2026, 1, 5, 9, 0, tzinfo=UTC),
        next_at=datetime(2026, 1, 5, 9, 0, tzinfo=UTC),
        recurrence="weekly",
        weekdays="0,2,4",
        ends_on=date(2026, 6, 1),
        archived_at=datetime(2026, 5, 1, 12, 0, tzinfo=UTC),
    )

    form_page = await client.get(f"/reminders/{reminder_id}/copy")
    assert form_page.status_code == 200
    assert "Копия напоминания — Копировать меня" in form_page.text
    assert 'action="/reminders"' in form_page.text
    assert 'name="title" value="Копировать меня"' in form_page.text
    assert "заметки копии" in form_page.text
    assert 'name="start_date" value="2026-05-11"' in form_page.text
    assert 'name="start_time" value="09:00"' in form_page.text
    assert 'value="weekly" selected' in form_page.text
    assert 'value="0"' in form_page.text and "checked" in form_page.text
    assert 'name="ends_on" value="2026-06-01"' in form_page.text
    assert 'name="is_active" checked' in form_page.text

    response = await client.post(
        "/reminders",
        data={
            "title": "Копия",
            "notes": "заметки копии",
            "start_date": "2026-05-11",
            "start_time": "09:00",
            "recurrence": "weekly",
            "weekdays": ["0", "2", "4"],
            "ends_on": "2026-06-01",
            "is_active": "on",
        },
    )
    assert response.status_code == 303
    async with session_factory() as session:
        original = await session.get(Reminder, reminder_id)
        assert original is not None
        assert original.archived_at is not None
        assert original.title == "Копировать меня"
        copy = await session.scalar(
            select(Reminder).where(Reminder.title == "Копия")
        )
        assert copy is not None
        assert copy.id != reminder_id
        assert copy.archived_at is None
        assert copy.is_active is True
        assert copy.notes == "заметки копии"
        assert copy.weekdays == "0,2,4"
        assert reminders.ensure_utc(copy.next_at) > datetime(2026, 5, 10, tzinfo=UTC)


async def test_archived_reminder_cannot_be_edited_or_toggled(
    client, session_factory
):
    await _login(client)
    async with session_factory() as session:
        admin = await session.scalar(select(User).where(User.username == "admin"))
    archived_at = datetime(2026, 5, 1, 12, 0, tzinfo=UTC)
    reminder_id = await _add_archived(
        session_factory,
        admin.id,
        "Нельзя менять",
        archived_at=archived_at,
    )

    edit = await client.get(f"/reminders/{reminder_id}/edit")
    assert edit.status_code == 303
    assert edit.headers["location"].startswith("/reminders/archive?error=")

    updated = await client.post(
        f"/reminders/{reminder_id}", data=_once_form("Попытка изменить")
    )
    assert updated.status_code == 303
    assert updated.headers["location"].startswith("/reminders/archive?error=")

    toggled = await client.post(f"/reminders/{reminder_id}/toggle")
    assert toggled.status_code == 303
    assert toggled.headers["location"].startswith("/reminders/archive?error=")

    async with session_factory() as session:
        stored = await session.get(Reminder, reminder_id)
        assert stored.title == "Нельзя менять"
        assert stored.is_active is False
        assert stored.archived_at is not None


async def test_foreign_archive_and_copy_are_hidden(client, session_factory):
    await _add_user(session_factory, "alice", "alice-pass")
    async with session_factory() as session:
        admin = await session.scalar(select(User).where(User.username == "admin"))
    reminder_id = await _add_archived(session_factory, admin.id, "admin-archive")

    await _login_as(client, "alice", "alice-pass")
    archive = await client.get("/reminders/archive")
    assert archive.status_code == 200
    assert "admin-archive" not in archive.text
    assert (await client.get(f"/reminders/{reminder_id}/copy")).status_code == 404
    assert (
        await client.post(f"/reminders/{reminder_id}/delete")
    ).status_code == 404


async def test_dashboard_shows_reminder_and_week_load(client, session_factory):
    await _login(client)
    await client.post("/reminders", data=_once_form("Дашборд-напоминание"))
    response = await client.get("/")
    assert response.status_code == 200
    assert "Дашборд-напоминание" in response.text
    assert "Напоминания" in response.text


async def test_theme_accepts_three_themes(client, session_factory):
    await _login(client)
    for theme in ("ops", "paper", "signal"):
        response = await client.post("/theme", data={"theme": theme})
        assert response.status_code == 200
        assert response.json()["ok"] is True
        async with session_factory() as session:
            user = await session.scalar(
                select(User).where(User.username == "admin")
            )
            assert user.theme == theme

    await client.post("/theme", data={"theme": "paper"})
    page = await client.get("/")
    assert 'data-theme="paper"' in page.text

    invalid = await client.post("/theme", data={"theme": "blue"})
    assert invalid.status_code == 400
    assert invalid.json()["ok"] is False
