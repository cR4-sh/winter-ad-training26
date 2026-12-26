# guzno

## Кратко

В `guzno` четыре независимые уязвимости: SQL-инъекция в Keycloak-ветке
аутентификации, SSRF через адрес камеры, IDOR при чтении preview камеры и
отсутствие проверки владельца в WebSocket-командах. Флаги лежат в трёх местах:
`displayName`, аватар и preview камеры.

## Базовый сценарий

Сервис — панель СКУД учебного заведения. После регистрации оператор попадает в
панель со списком учеников, дверями и камерами; у оператора есть профиль с
именем и аватаркой, у камеры — адрес источника и загружаемое preview.

### Все фичи

- регистрация и вход по паролю и по Keycloak-токену;
- профиль: `displayName` и аватар;
- камеры и другие устройства: создание, активация, `pulse`, удаление;
- preview камеры (PNG, JPEG или MP4);
- получение кадра по WebSocket и сохранение снимка в архив;
- каталог студентов с редактированием и аватарами;
- настройки видеоархива.

Предсозданных пользователей и ролей нет: `users` и `user_options` стартуют
пустыми. Сидовые юниты 1–5 общие, созданные оператором — принадлежат ему.


## Уязвимости

### 1. SQL-инъекция в `sub` Keycloak-токена

Ветка `authType == "keycloak"` разбирает присланный токен без проверки подписи:

```go
claims, err := auth.UnpackUnsignedClaims(input.KeyCloakAccessToken)
// ...
user, err := s.db.GetKeycloakUser(claims.Subject)
```

`UnpackUnsignedClaims` делит токен по точкам, декодирует только payload и
проверяет `exp` и непустой `sub`. Полученное значение `subject` попадает в
SQL-строку через `fmt.Sprintf`:

```go
statement := fmt.Sprintf(`SELECT u.user_id, u.login, u.display_name
    FROM users AS u JOIN user_options AS uo ON uo.user_id = u.user_id
    WHERE uo.subject = '%s' AND u.active = 1 LIMIT 1`, subject)
```

Таблица `user_options` пустая, поэтому без инъекции ветка никого не находит.
UNION-инъекция срабатывает и возвращает три столбца: `user_id`, `login`,
`display_name`. Значение `display_name` возвращается в JSON-ответе
`/api/system/auth` как `user.displayName`, то есть прямой канал чтения БД.

### 2. SSRF через адрес камеры

`address` камеры не проходит проверку схемы или хоста. `POST /api/units`
сохраняет любую строку, а активация юнита (и WS-команда `camera_live_init`)
вызывают `media.FetchFrame(address)`:

```go
req, err := http.NewRequest(http.MethodGet, address, nil)
req.SetBasicAuth("admin", "admin")
```

Это обычный GET из контейнера, следование редиректам включено. Внутренний
loopback-endpoint отдаёт файл аватара по логину:

```text
GET http://127.0.0.1:8082/users/<login>/avatar
```

Именно поэтому флаг-аватар можно прочитать снаружи только через SSRF. Чтобы
увидеть ответ, используется поле `image` события `camera_image`: кадр
декодируется из base64 и QR-код читается сканером.

### 3. IDOR при чтении preview камеры

В `unitAction` ветка `preview` выполняется до проверки `CanManage`:

```go
if action == "preview" {
    s.preview(w, r, id, session.User.ID)
    return
}
```

А для GET-запроса `preview` просто отдаёт файл по `id`:

```go
case http.MethodGet:
    serveMedia(w, s.previewDir, id, "camera preview was not found")
```

Метаданные preview (`OwnerID`) при чтении не сравниваются с `session.User.ID`.
При этом POST-загрузка защищена правильно: проверяются и `device.CanManage`, и
существующий владелец preview.

### 4. WebSocket: нет проверки владельца камеры

`webSocket` проверяет только валидность сессии, `checkCommand` — подписку и
состояние потока, а `runCommand`/`openCamera` — только
`type == camera && enabled`. `owner_id` не проверяется, поэтому любой
залогиненный оператор может отправить `camera_live_init`, `camera_ack`,
`camera_photo` или `camera_live_close` для чужого `DeviceID`.

```go
case "camera_live_init":
    size, err := s.openCamera(id)
    ...
    return sock.writeEvent("camera_image", map[string]any{
        "DeviceID": id, "PointID": cmd.PointID, "bytes": size,
        "image": base64.StdEncoding.EncodeToString(image),
    })
```

Для варианта 4 чекер кладёт флаг в аватар владельца, а `address` его камеры
указывает на внутренний endpoint этого аватара. Атакующему известен только
`camera_id`: адрес чужой камеры скрыт в `/api/units`, но WS позволяет серверу
самому сходить по нему и вернуть кадр в `image`.


## Как фиксить

- **SQL-инъекция.** Передавать `subject` параметром запроса, не собирать SQL
  через `fmt.Sprintf`; проверять подпись Keycloak-токена и допустимые символы
  `sub`.
- **SSRF.** Валидировать `address` (только http/https и разрешённые хосты),
  запрещать loopback/private-диапазоны и резолвить DNS перед проверкой; закрыть
  внутренний avatar-endpoint или требовать на нём аутентификацию.
- **IDOR.** В `preview`/`serveMedia` проверять `meta.OwnerID == session.User.ID`
  для GET-запроса; единый owner-check для всех операций с preview.
- **WS-IDOR.** Проверять `device.CanManage(session.User.ID)` для всех
  WS-команд над камерой; не отдавать содержимое кадра без прав; не показывать
  чужим пользователям `address`.

