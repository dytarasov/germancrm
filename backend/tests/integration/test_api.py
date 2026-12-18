from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from crm.domain.clock import business_today

# Даты в тестах — по бизнес-календарю (Москва), как и в SQL репозиториев.
TODAY = business_today()


async def test_unauthorized_401(api):
    resp = await api.get("/api/orders")
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "unauthorized"


async def test_wrong_password(api):
    resp = await api.post("/api/auth/login", json={"password": "nope"})
    assert resp.status_code == 401


async def test_login_rate_limit(api):
    for _ in range(10):
        resp = await api.post("/api/auth/login", json={"password": "nope"})
        assert resp.status_code == 401
    resp = await api.post("/api/auth/login", json={"password": "nope"})
    assert resp.status_code == 429
    assert "попыток" in resp.json()["error"]["message"]
    # верный пароль тоже заблокирован до конца окна — защита от перебора
    resp = await api.post("/api/auth/login", json={"password": "test-pass"})
    assert resp.status_code == 429


async def test_healthz_open(api):
    resp = await api.get("/healthz")
    assert resp.status_code == 200


async def test_login_ban_after_5_fails_from_one_ip(api):
    evil = {"X-Forwarded-For": "5.6.7.8"}
    for _ in range(4):
        resp = await api.post("/api/auth/login", json={"password": "nope"}, headers=evil)
        assert resp.status_code == 401
    # пятый промах — бан на 48 часов
    resp = await api.post("/api/auth/login", json={"password": "nope"}, headers=evil)
    assert resp.status_code == 429
    assert "заблокирован" in resp.json()["error"]["message"]
    # даже верный пароль с забаненного IP не пускаем
    resp = await api.post("/api/auth/login", json={"password": "test-pass"}, headers=evil)
    assert resp.status_code == 429
    # другой IP живёт своей жизнью
    resp = await api.post(
        "/api/auth/login",
        json={"password": "test-pass"},
        headers={"X-Forwarded-For": "8.8.4.4"},
    )
    assert resp.status_code == 204


async def test_ban_listed_and_removable_in_crm(api):
    evil = {"X-Forwarded-For": "5.6.7.8"}
    for _ in range(5):
        await api.post("/api/auth/login", json={"password": "nope"}, headers=evil)
    # владелец заходит со своего IP и видит атаку
    resp = await api.post("/api/auth/login", json={"password": "test-pass"})
    assert resp.status_code == 204
    resp = await api.get("/api/security/bans")
    assert resp.status_code == 200
    bans = resp.json()
    row = next(b for b in bans if b["ip"] == "5.6.7.8")
    assert row["fails"] == 5
    assert row["banned_until"] is not None
    # снимает бан — IP снова может логиниться
    resp = await api.delete("/api/security/bans/5.6.7.8")
    assert resp.status_code == 204
    resp = await api.post("/api/auth/login", json={"password": "test-pass"}, headers=evil)
    assert resp.status_code == 204


async def test_successful_login_resets_fail_counter(api):
    ip = {"X-Forwarded-For": "5.6.7.8"}
    for _ in range(4):
        await api.post("/api/auth/login", json={"password": "nope"}, headers=ip)
    resp = await api.post("/api/auth/login", json={"password": "test-pass"}, headers=ip)
    assert resp.status_code == 204
    # счётчик стёрт: новые 4 промаха — ещё не бан
    for _ in range(4):
        resp = await api.post("/api/auth/login", json={"password": "nope"}, headers=ip)
    assert resp.status_code == 401


async def test_docs_closed_without_auth(api):
    assert (await api.get("/api/openapi.json")).status_code == 401
    assert (await api.get("/api/docs")).status_code == 401


async def test_openapi_schema_generates(authed):
    """Регрессия: аннотация RedirectResponse в oauth_callback роняла генерацию схемы."""
    resp = await authed.get("/api/openapi.json")
    assert resp.status_code == 200
    assert resp.json()["info"]["title"] == "shaprivezu"


async def test_full_order_lifecycle(authed):
    # клиент
    resp = await authed.post(
        "/api/clients", json={"name": "Петров", "telegram_url": "https://t.me/petrov"}
    )
    assert resp.status_code == 201, resp.text
    client_id = resp.json()["id"]

    # заказ в момент покупки — минимум полей
    resp = await authed.post(
        "/api/orders",
        json={
            "client_id": client_id,
            "store": "Amazon",
            "items": "iPhone 17 Pro 256GB",
            "purchase_price_usd": "1050.00",
            "promised_date": str(TODAY + timedelta(days=21)),
        },
    )
    assert resp.status_code == 201, resp.text
    order = resp.json()
    order_id = order["id"]
    assert order["status"] == "purchased"
    assert order["commission_usd"] is None
    assert order["due_usd"] is None  # комиссия не задана — остаток не определён

    # трек
    resp = await authed.post(
        f"/api/orders/{order_id}/tracks",
        json={"tracking_number": "1z 999 aa1 0123 456 784", "carrier": "ups"},
    )
    assert resp.status_code == 201
    assert resp.json()["tracking_number"] == "1Z999AA10123456784"

    # статусы вперёд по степперу
    for status in ("shipped", "at_warehouse", "in_flight", "delivered"):
        resp = await authed.post(f"/api/orders/{order_id}/status", json={"status": status})
        assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "delivered"

    # платежи частями
    for amount in ("500.00", "300.00"):
        resp = await authed.post(
            f"/api/orders/{order_id}/payments", json={"amount_usd": amount}
        )
        assert resp.status_code == 201

    # закрыть без комиссии нельзя — 409 с точным кодом
    resp = await authed.post(f"/api/orders/{order_id}/close")
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "commission_required"

    # вес + комиссия (веc*50 подсказывает фронт, поле одно)
    resp = await authed.patch(
        f"/api/orders/{order_id}", json={"weight_kg": "2.4", "commission_usd": "120.00"}
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["finance"]["revenue_usd"] == "1170.00"
    assert body["finance"]["paid_usd"] == "800.00"
    assert body["finance"]["due_usd"] == "370.00"

    resp = await authed.post(f"/api/orders/{order_id}/close")
    assert resp.status_code == 200
    assert resp.json()["status"] == "closed"
    assert resp.json()["closed_at"] is not None
    # закрыт = оплачен: остаток обнуляется, хотя внесено 800 из 1170
    assert Decimal(resp.json()["finance"]["due_usd"]) == 0

    # история: purchased -> ... -> closed, все manual
    resp = await authed.get(f"/api/orders/{order_id}/status-history")
    history = resp.json()
    assert history[0]["new_status"] == "closed"
    assert all(h["source"] == "manual" for h in history)

    # дашборд видит прибыль месяца
    resp = await authed.get("/api/dashboard")
    dash = resp.json()
    assert dash["month_commissions_usd"] == "120.00"
    assert dash["orders_in_progress"] == 0

    # отчёт за месяц
    resp = await authed.get(
        "/api/reports/money",
        params={"from": str(TODAY.replace(day=1)), "to": str(TODAY)},
    )
    report = resp.json()
    assert report["commissions_usd"] == "120.00"
    assert len(report["orders"]) == 1


async def test_copy_and_cancel(authed):
    resp = await authed.post("/api/clients", json={"name": "Сидоров"})
    client_id = resp.json()["id"]
    resp = await authed.post(
        "/api/orders",
        json={
            "client_id": client_id,
            "store": "StockX",
            "items": "Кроссовки",
            "purchase_price_usd": "250.00",
            "commission_usd": "60.00",
            "store_order_number": "SX-1001",
        },
    )
    order_id = resp.json()["id"]

    resp = await authed.post(f"/api/orders/{order_id}/cancel")
    assert resp.status_code == 200
    assert resp.json()["status"] == "cancelled"

    resp = await authed.post(f"/api/orders/{order_id}/copy")
    assert resp.status_code == 201
    copy = resp.json()
    assert copy["copied_from"] == order_id
    assert copy["status"] == "purchased"
    assert copy["store_order_number"] is None
    assert copy["commission_usd"] == "60.00"

    # отменённый ушёл из активных, но остался в истории
    resp = await authed.get("/api/orders", params={"active": "true"})
    active_ids = [o["id"] for o in resp.json()]
    assert copy["id"] in active_ids and order_id not in active_ids
    resp = await authed.get("/api/orders")
    assert order_id in [o["id"] for o in resp.json()]


async def test_refund_flow(authed):
    resp = await authed.post("/api/clients", json={"name": "Кузнецов"})
    client_id = resp.json()["id"]
    resp = await authed.post(
        "/api/orders",
        json={
            "client_id": client_id,
            "store": "BestBuy",
            "items": "Наушники",
            "purchase_price_usd": "300.00",
            "commission_usd": "80.00",
        },
    )
    order_id = resp.json()["id"]
    resp = await authed.post(
        f"/api/orders/{order_id}/refund",
        json={"refunded_amount_usd": "300.00", "commission_usd": "0.00"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "refunded"
    assert body["refunded_amount_usd"] == "300.00"
    assert body["commission_usd"] == "0.00"


async def test_unmatched_tracks_and_assign(authed):
    resp = await authed.post("/api/clients", json={"name": "Фёдоров"})
    client_id = resp.json()["id"]
    resp = await authed.post(
        "/api/orders",
        json={
            "client_id": client_id,
            "store": "Amazon",
            "items": "Запчасти",
            "purchase_price_usd": "150.00",
        },
    )
    order_id = resp.json()["id"]

    # «пришёл трек, чей — непонятно»
    resp = await authed.post("/api/tracks", json={"tracking_number": "9400111899223197428490"})
    assert resp.status_code == 201
    track = resp.json()
    assert track["order_id"] is None
    assert track["match_status"] == "open"

    resp = await authed.get("/api/tracks", params={"unmatched": "true"})
    assert len(resp.json()) == 1

    resp = await authed.get(f"/api/tracks/{track['id']}/suggestions")
    assert resp.status_code == 200
    suggestions = resp.json()
    assert suggestions and suggestions[0]["order_id"] == order_id

    resp = await authed.post(f"/api/tracks/{track['id']}/assign", json={"order_id": order_id})
    assert resp.json()["match_status"] == "linked"
    resp = await authed.get("/api/tracks", params={"unmatched": "true"})
    assert resp.json() == []


async def test_order_items_lifecycle(authed):
    resp = await authed.post("/api/clients", json={"name": "Орлов"})
    client_id = resp.json()["id"]

    # заказ сразу со ссылками — каждая становится позицией
    resp = await authed.post(
        "/api/orders",
        json={
            "client_id": client_id,
            "store": "Amazon",
            "items": "Телефон + аксессуары",
            "purchase_price_usd": "1200.00",
            "links": ["https://amazon.com/dp/B0AAA", "https://amazon.com/dp/B0BBB"],
        },
    )
    assert resp.status_code == 201, resp.text
    order = resp.json()
    order_id = order["id"]
    assert [i["url"] for i in order["order_items"]] == [
        "https://amazon.com/dp/B0AAA",
        "https://amazon.com/dp/B0BBB",
    ]

    # добавить позицию с названием и количеством
    resp = await authed.post(
        f"/api/orders/{order_id}/items",
        json={"title": "Чехол MagSafe", "quantity": 2},
    )
    assert resp.status_code == 201
    item_id = resp.json()["id"]

    # пустая позиция запрещена
    resp = await authed.post(f"/api/orders/{order_id}/items", json={})
    assert resp.status_code == 422

    resp = await authed.patch(
        f"/api/orders/{order_id}/items/{item_id}", json={"quantity": 3}
    )
    assert resp.json()["quantity"] == 3

    # поиск находит заказ по названию позиции
    resp = await authed.get("/api/orders", params={"search": "magsafe"})
    assert [o["id"] for o in resp.json()] == [order_id]

    # копия забирает позиции с собой
    resp = await authed.post(f"/api/orders/{order_id}/copy")
    copy = resp.json()
    assert len(copy["order_items"]) == 3

    resp = await authed.delete(f"/api/orders/{order_id}/items/{item_id}")
    assert resp.status_code == 204
    resp = await authed.get(f"/api/orders/{order_id}")
    assert len(resp.json()["order_items"]) == 2


async def test_numeric_overflow_is_422(authed):
    """Регрессия: цена, не влезающая в NUMERIC(12,2), давала 500 вместо 422."""
    resp = await authed.post("/api/clients", json={"name": "Богатов"})
    client_id = resp.json()["id"]
    resp = await authed.post(
        "/api/orders",
        json={
            "client_id": client_id,
            "store": "Amazon",
            "items": "Слишком дорого",
            "purchase_price_usd": "99999999999.99",
        },
    )
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "value_out_of_range"

    resp = await authed.post(
        "/api/orders",
        json={
            "client_id": client_id,
            "store": "Amazon",
            "items": "Ок",
            "purchase_price_usd": "10.00",
        },
    )
    order_id = resp.json()["id"]
    resp = await authed.post(
        f"/api/orders/{order_id}/payments", json={"amount_usd": "99999999999.99"}
    )
    assert resp.status_code == 422


async def test_client_delete_conflict(authed):
    resp = await authed.post("/api/clients", json={"name": "Смирнов"})
    client_id = resp.json()["id"]
    await authed.post(
        "/api/orders",
        json={
            "client_id": client_id,
            "store": "eBay",
            "items": "Часы",
            "purchase_price_usd": "80.00",
        },
    )
    resp = await authed.delete(f"/api/clients/{client_id}")
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "entity_in_use"


async def test_delete_order_with_payments(authed):
    """Активный заказ с платежами не удаляется; отменённый — удаляется вместе
    с платежами, после чего клиента можно удалить."""
    resp = await authed.post("/api/clients", json={"name": "Удаляемый"})
    client_id = resp.json()["id"]
    resp = await authed.post(
        "/api/orders",
        json={
            "client_id": client_id,
            "store": "eBay",
            "items": "Часы",
            "purchase_price_usd": "80.00",
        },
    )
    order_id = resp.json()["id"]
    resp = await authed.post(f"/api/orders/{order_id}/payments", json={"amount_usd": "50"})
    assert resp.status_code == 201

    resp = await authed.delete(f"/api/orders/{order_id}")
    assert resp.status_code == 409  # активный заказ с деньгами одним кликом не стереть

    assert (await authed.post(f"/api/orders/{order_id}/cancel")).status_code == 200
    resp = await authed.delete(f"/api/orders/{order_id}")
    assert resp.status_code == 204
    assert (await authed.get(f"/api/orders/{order_id}")).status_code == 404

    resp = await authed.delete(f"/api/clients/{client_id}")
    assert resp.status_code == 204


async def test_settings_view_and_patch(authed):
    resp = await authed.get("/api/settings")
    assert resp.status_code == 200
    body = resp.json()
    assert body["llm_model"]
    assert body["gmail"]["connected"] is False

    resp = await authed.patch(
        "/api/settings",
        json={"llm_model": "openai/gpt-5-mini", "whitelist_domains": ["amazon.com", "b-h.com"]},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["llm_model"] == "openai/gpt-5-mini"
    assert "b-h.com" in body["whitelist_domains"]


async def test_mail_health_without_setup(authed):
    resp = await authed.get("/api/mail/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["gmail_connected"] is False
    assert body["configured"] is False


async def test_create_order_with_weight_date_and_comment(authed):
    resp = await authed.post("/api/clients", json={"name": "С весом"})
    client_id = resp.json()["id"]
    resp = await authed.post(
        "/api/orders",
        json={
            "client_id": client_id,
            "store": "Amazon",
            "items": "Кроссовки",
            "purchase_price_usd": "100",
            "weight_kg": "1.5",
            "purchased_on": "2026-10-01",
            "comment": "подарок",
        },
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["weight_kg"] == "1.500" or float(body["weight_kg"]) == 1.5
    assert float(body["commission_usd"]) == 75.0  # 1.5 кг × тариф $50
    assert body["purchased_on"] == "2026-10-01"
    assert body["comment"] == "подарок"


async def test_client_ledger_balance_debt_and_profit(authed):
    """Лента клиента без заказов: долг = закупки + доставки − оплаты,
    доход (комиссия и доставка) идёт в прибыль по дате строки."""
    resp = await authed.post("/api/clients", json={"name": "Оптовик"})
    client_id = resp.json()["id"]
    today = (await authed.get("/api/dashboard")).json()
    base_debt = float(today["clients_debt_usd"])

    url = f"/api/clients/{client_id}/ledger"
    resp = await authed.post(
        url, json={"kind": "purchase", "purchase_usd": "200", "income_usd": "20"}
    )
    assert resp.status_code == 201
    resp = await authed.post(
        url, json={"kind": "delivery", "income_usd": "500", "weight_kg": "10", "paid_usd": "99"}
    )
    assert resp.status_code == 201
    delivery = resp.json()
    assert float(delivery["paid_usd"]) == 0  # у доставки оплаты нет — сервер обнуляет
    resp = await authed.post(url, json={"kind": "payment", "paid_usd": "300"})
    payment_id = resp.json()["id"]

    # невалидные строки
    assert (await authed.post(url, json={"kind": "payment"})).status_code == 422
    assert (await authed.post(url, json={"kind": "delivery"})).status_code == 422

    detail = (await authed.get(f"/api/clients/{client_id}")).json()
    assert len(detail["ledger"]) == 3
    assert float(detail["debt_usd"]) == 420  # 200 + 20 + 500 − 300
    assert float(detail["earned_usd"]) == 520

    clients = (await authed.get("/api/clients")).json()
    assert float(next(c for c in clients if c["id"] == client_id)["debt_usd"]) == 420

    dash = (await authed.get("/api/dashboard")).json()
    assert float(dash["clients_debt_usd"]) == base_debt + 420
    assert float(dash["month_commissions_usd"]) == 520

    report = (
        await authed.get(
            "/api/reports/money",
            params={"from": str(TODAY.replace(day=1)), "to": str(TODAY)},
        )
    ).json()
    assert float(report["commissions_usd"]) == 520
    assert {o["id"] for o in report["orders"]} == {None}
    assert {o["client_id"] for o in report["orders"]} == {client_id}

    # переплата не уходит в минус долга
    resp = await authed.patch(f"/api/ledger/{payment_id}", json={"paid_usd": "1000"})
    assert resp.status_code == 200
    detail = (await authed.get(f"/api/clients/{client_id}")).json()
    assert float(detail["debt_usd"]) == 0

    # клиента с лентой не удалить; строку — можно
    assert (await authed.delete(f"/api/clients/{client_id}")).status_code == 409
    assert (await authed.delete(f"/api/ledger/{payment_id}")).status_code == 204
    assert (await authed.delete(f"/api/ledger/{payment_id}")).status_code == 404


async def test_order_delivery_method_and_urgent(authed):
    resp = await authed.post("/api/clients", json={"name": "Срочный"})
    client_id = resp.json()["id"]
    base = {"client_id": client_id, "store": "eBay", "purchase_price_usd": "10"}
    resp = await authed.post(
        "/api/orders",
        json={**base, "items": "Горит", "is_urgent": True, "delivery_method": "pickup"},
    )
    urgent = resp.json()
    assert urgent["is_urgent"] is True and urgent["delivery_method"] == "pickup"
    resp = await authed.post("/api/orders", json={**base, "items": "Обычный"})
    plain = resp.json()
    assert plain["delivery_method"] is None and plain["is_urgent"] is False

    # срочный создан раньше, но в списке идёт первым
    rows = (await authed.get("/api/orders", params={"client_id": client_id})).json()
    assert rows[0]["id"] == urgent["id"]

    resp = await authed.patch(
        f"/api/orders/{plain['id']}", json={"delivery_method": "ship", "is_urgent": True}
    )
    assert resp.json()["delivery_method"] == "ship" and resp.json()["is_urgent"] is True
    resp = await authed.patch(f"/api/orders/{plain['id']}", json={"delivery_method": None})
    assert resp.json()["delivery_method"] is None
    bad = await authed.patch(f"/api/orders/{plain['id']}", json={"delivery_method": "mail"})
    assert bad.status_code == 422


async def test_days_in_work_stops_at_delivery(authed, pool):
    resp = await authed.post("/api/clients", json={"name": "Сроки"})
    client_id = resp.json()["id"]
    resp = await authed.post(
        "/api/orders",
        json={
            "client_id": client_id,
            "store": "eBay",
            "items": "Часы",
            "purchase_price_usd": "10",
            "commission_usd": "2",
            "purchased_on": "2026-01-01",
        },
    )
    order_id = resp.json()["id"]
    await authed.post(f"/api/orders/{order_id}/status", json={"status": "delivered"})
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE order_status_history SET changed_at = CASE new_status "
            "WHEN 'delivered' THEN timestamptz '2026-01-11 12:00+03' "
            "ELSE timestamptz '2026-01-01 12:00+03' END WHERE order_id = $1",
            order_id,
        )
    get = lambda: authed.get(f"/api/orders/{order_id}")  # noqa: E731
    assert (await get()).json()["days_in_work"] == 10

    # закрытие после доставки счётчик не двигает
    await authed.post(f"/api/orders/{order_id}/close")
    assert (await get()).json()["days_in_work"] == 10
    rows = (await authed.get("/api/orders", params={"client_id": client_id})).json()
    assert rows[0]["days_in_work"] == 10

    # вернули в работу — снова считается до сегодня
    await authed.post(f"/api/orders/{order_id}/status", json={"status": "in_flight"})
    assert (await get()).json()["days_in_work"] > 10
