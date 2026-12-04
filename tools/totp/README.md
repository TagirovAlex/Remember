# TOTP для другого проекта

Готовый модуль второго фактора (RFC 6238), вырезанный из AWG-Router:
`totp.py` — только стандартная библиотека Python, без Flask/FastAPI и без БД.

## Откуда это в AWG-Router

| Что | Где |
|---|---|
| Генерация секрета, HMAC-SHA1, проверка кода, хранение | `awg-router/app/totp.py` |
| Маршруты `totp/setup`, `totp/enable`, `totp/disable`, вход с кодом | `awg-router/app/api/auth.py` |
| Экран включения 2FA, QR/ссылка, ввод кода | `awg-router/app/static/js/settings.js` |
| Инвалидация всех сессий при включении/выключении | `sec_tag()` в `app/api/auth.py` |
| Тесты (векторы RFC 6238, повтор кода) | `awg-router/tests/test_core.py` |

## Как устроена привязка к приложению

1. **`setup`** — сервер генерирует случайный секрет 160 бит и отдаёт:
   - `secret` — base32-строку (её можно ввести вручную);
   - `uri` — `otpauth://totp/...`, из него клиент рисует QR-код.
2. Пользователь сканирует QR в Google Authenticator / Aegis / 1Password и вводит
   первый код.
3. **`enable`** — сервер проверяет код по этому секрету и **только после этого**
   сохраняет секрет. Пока код не подтверждён, 2FA не включена.
4. **Вход** — сначала пароль. Если секрет сохранён, сервер отвечает
   `need_code: true` и ждёт шестизначный код. Код принимается в текущем
   30-секундном шаге и в соседнем (расхождение часов).
5. **Защита от повтора** — вместе с секретом хранится `last_step`; код из уже
   принятого шага второй раз не сработает.
6. **Выключение** — только по действующему коду (или вручную удалить файл на
   сервере, если телефон потерян).

## Быстрый старт

```python
from totp import TOTP

totp = TOTP("/var/lib/myapp/totp.json", issuer="My App")

# 1. Выдать пользователю QR
setup = totp.begin_setup("user@example.com")
# setup["uri"] -> отрисовать QR, setup["secret"] -> сохранить в серверной сессии

# 2. Пользователь ввёл первый код
if not totp.confirm_setup(setup, code):
    raise ValueError("неверный код")

# 3. При входе
if totp.enabled and not totp.verify(code):
    raise ValueError("неверный код")
```

`confirm_setup` принимает словарь `setup` целиком: секрет должен храниться
**на сервере** (в сессии/БД), а не в cookie клиента. В модуле нет глобального
состояния, поэтому он работает и с несколькими worker-процессами.

## Пример для Flask

```python
from flask import Flask, session, request, abort, jsonify
from totp import TOTP

app = Flask(__name__)
app.secret_key = "..."  # серверный секрет подписи cookie
totp = TOTP("/var/lib/myapp/totp.json", issuer="My App")

@app.post("/api/2fa/setup")
def setup_2fa():
    s = totp.begin_setup(current_user.email)
    session["totp_setup"] = {"secret": s["secret"], "created": s["created"]}
    return jsonify(secret=s["secret"], uri=s["uri"])

@app.post("/api/2fa/enable")
def enable_2fa():
    s = session.pop("totp_setup", None)
    if not s or not totp.confirm_setup(s, (request.json or {}).get("code")):
        abort(403)
    # здесь же инвалидируйте остальные сессии пользователя
    return jsonify(ok=True)

@app.post("/api/login")
def login():
    user = check_password(request.json["username"], request.json["password"])
    if not user:
        abort(401)
    if totp.enabled:
        code = (request.json or {}).get("code")
        if not code:
            return jsonify(ok=False, need_code=True)
        if not totp.verify(code):
            abort(403)
    create_session(user)
    return jsonify(ok=True)
```

## CLI

```bash
python totp.py --path /var/lib/myapp/totp.json --issuer "My App" setup
python totp.py --path /var/lib/myapp/totp.json verify 123456
python totp.py --path /var/lib/myapp/totp.json disable 123456
python totp.py --path /var/lib/myapp/totp.json status
```

## Что модуль НЕ делает — добавьте в своём проекте

- **Ограничение попыток.** TOTP-код — 6 цифр. Без лимита его можно подобрать.
  В AWG-Router: не более 10 неверных кодов за 10 минут **суммарно по всем IP**,
  после чего вход по коду закрыт до конца окна (`CODE_WINDOW`, `CODE_MAX` в
  `app/api/auth.py`). Пароль при этом всё равно проверяется первым.
- **Инвалидация сессий.** В AWG-Router в подпись сессии входит хеш пароля и
  секрет TOTP (`sec_tag()`), поэтому включение/выключение 2FA и смена пароля
  разлогинивают все устройства.
- **Резервный доступ.** Держите способ выключить 2FA при потере телефона:
  удаление файла секрета по SSH/админке — но только с проверкой прав.
- **TLS.** Код и пароль нельзя передавать по HTTP.

## Безопасность

- Файл секрета создаётся с правами `0600`, запись атомарная (`tmp` + `fsync` +
  `rename`), чтобы после сбоя питания 2FA не выключилась сама.
- Секрет не логируется. В QR/`uri` он есть по определению — не отправляйте
  `uri` в логи и аналитику.
- Секрет в резервных копиях = второй фактор в резервных копиях. Шифруйте бэкапы.
- Часы сервера должны быть синхронизированы (NTP), иначе коды не сойдутся.
  Допуск ±30 секунд уже заложен.
- SHA-1 здесь — не «сломанный SHA-1», а обязательный HMAC-SHA1 из RFC 6238:
  так его считают все приложения-аутентификаторы.
