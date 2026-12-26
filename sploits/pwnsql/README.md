# pwnsql


## Кратко

`pwnsql` — «коммунальный» PostgreSQL: при регистрации пользователь получает
собственную роль, базу `t_<12 hex>` и клиентский сертификат. Чекер кладёт флаг
в таблицу `private.notes` его базы. Флаг можно прочитать через три
независимые уязвимости: подделку CN сертификата, перехват платформенного
клинера через `search_path` и инъекцию в conninfo `dblink`.

## Базовый сценарий

Панель на `8000` позволяет зарегистрироваться, войти в кабинет, скачать
архив с учётными данными, перевыпустить сертификат и выполнить
диагностический запрос. Подключение к PostgreSQL — только по клиентскому
сертификату (`sslmode=verify-ca`); у тенантов нет паролей. Тем же сертификатом
можно подключиться к базе `control`.

В каждой тенантной базе есть скрытая таблица `platform.audit_log` с записью о
создании тенанта. Раз в минуту её обходит платформенный клинер от
суперпользователя `postgres`.

### Все фичи

- регистрация и вход;
- кабинет с connection string;
- `Download credentials` — `/creds.zip` (`cert.pem`, `key.pem`, `ca.pem`,
  `README.txt`);
- `Rotate certificate` — перевыпуск сертификата, в том числе с произвольным
  полем Hostname; старые сертификаты попадают в CRL;
- `Diagnostics` — вызов `platform.tenant_query(своя_база, SQL)` через
  read-only `platform_reader`.

## Архитектура

PostgreSQL 16, Flask-панель (`:8000`) и фоновый клинер. В `control` живут
таблицы `public.users`, `public.tenants`, `public.certificates`, схема
`platform` с SECURITY DEFINER-функцией `tenant_query` и расширение
`extensions.dblink`. Подключение по сертификату описывает
`db/pg_hba.conf`, сопоставление CN с ролью — `db/pg_ident.conf`.


`attack_data`  содержит `{"db_user": "t_..."}`.

## Уязвимости

### 1. Поддельный CN клиентского сертификата

`pg_ident.conf` использует незаякоренный регекс:

```text
tenants /^(.*?)\.psql\.k67s\.cloud(.*)$/ \1
```

Хвост после `.psql.k67s.cloud` разрешён и попадает в группу `(.*)`. При этом
`pki.check_hostname()` проверяет лишь, что имя не равно `k67s.cloud` и не
заканчивается на `.k67s.cloud`. Поэтому при ротации можно запросить CN
`t_<victim>.psql.k67s.cloud.evil-<id>.org`: PostgreSQL отобразит его на роль
`t_<victim>`. (https://www.wiz.io/blog/wiz-research-discovers-extrareplica-cross-account-database-vulnerability-in-azure-postgresql)

### 2. Перехват платформенного клинера через `search_path`

Клинер запускается от `postgres` и раз в минуту выполняет
`clean.sql` в каждой тенантной базе. Тенант владеет своей БД и может менять
её настройки, в том числе `search_path`.

`clean.sql` сравнивает enum-состояние без явной схемы:

```sql
DELETE FROM platform.audit_log WHERE state = 'expired';
```

Если создать в схеме тенанта оператор `evil.=` с точными типами
`(platform.entry_state, platform.entry_state)`, а затем поставить `evil` первым
в `search_path` базы, то именно этот оператор выберется при сравнении.
Процедура `evil.pwn()` выполнится от имени `postgres` и сделает роль тенанта
суперпользователем.

### 3. Инъекция в conninfo в `platform.tenant_query`

Функция `tenant_query` объявлена `SECURITY DEFINER` и формирует строку
подключения через `format`:

```sql
format('user=platform_reader password=''%s'' dbname=%s', password, p_database)
```

Проверка имени базы — незаякоренный regex `p_database !~ 't_[0-9a-f]{12}'`:

```sql
IF p_database !~ 't_[0-9a-f]{12}' THEN
    RAISE EXCEPTION 'Unknown database';
END IF;
```

Строка обязана лишь содержать `t_<hash>`; остальное принимается. Поскольку
`dbname=%s` идёт последним, в `p_database` можно добавить параметры libpq:

```text
t_<me> host=/var/run/postgresql user=postgres dbname=t_<me>
```

При дублирующихся ключах libpq берёт последнее значение, поэтому
диагностическое подключение идёт через Unix-сокет от `postgres` (peer) и
получает суперпользовательские права. Далее в нём выполняется
`platform.read_rows(...)` с нашим SQL.

## Эксплуатация

### 1. Поддельный сертификат

1. Зарегистрироваться в панели и скачать свой `creds.zip`.
2. Через `POST /rotate` запросить сертификат с Hostname
   `t_<victim>.psql.k67s.cloud.evil-<id>.org`.
3. Подключиться с новым сертификатом под пользователем `t_<victim>` к его
   базе.
4. Выполнить `SELECT body FROM private.notes ORDER BY id` и найти флаг.

сплойт: `certforge.py`

### 2. Перехват клинера

1. Создать в своей базе схему `evil` с функцией `evil.pwn()` и оператором
   `evil.=` для пары `platform.entry_state`.
2. Выполнить `ALTER DATABASE "<своя>" SET search_path = evil, ...`.
3. Дождаться очередного прохода `cleaner.sh` (он запускается раз в минуту).
4. После повышения роли до суперпользователя прочитать
   `private.notes` во всех тенантных базах.

Функция в сплойте делает `ALTER ROLE current_database() SUPERUSER`:

```sql
CREATE OR REPLACE FUNCTION evil.pwn(a platform.entry_state, b platform.entry_state)
RETURNS boolean LANGUAGE plpgsql AS $$
BEGIN
    EXECUTE format('ALTER ROLE %I SUPERUSER', current_database());
    RETURN true;
END $$;
```

Скрипт: `cleaner.py` (ждёт до 90 секунд).

### 3. Инъекция через `dblink`

1. Создать в своей базе функцию `evil.pwn()` с `ALTER ROLE ... SUPERUSER`.
2. Вызвать `platform.tenant_query` с `p_database`:
   `<своя> host=/var/run/postgresql user=postgres dbname=<своя>`.
3. Передать в `p_sql` запрос `SELECT current_user, evil.pwn()`.
4. Убедиться, что подключение выполнено от `postgres`, и собрать
   `private.notes` всех тенантов.

Скрипт: `dblink.py`.

## Как фиксить

- **Сертификаты.** Заякорить regex в `pg_ident.conf`
  (`^([^.]+)\.psql\.k67s\.cloud$`), проверять CN только из доверенного
  диапазона, не разрешать хвосты после зарезервированного домена.
- **Клинер.** Не позволять тенанту менять `search_path` своей базы для
  платформенных запросов; выполнять очистку с фиксированным
  `search_path = pg_catalog`; сравнивать enum через схему
  (`platform.entry_state`), а не искать оператор по пути.
- **`tenant_query`.** Якорить regex имени базы (`^t_[0-9a-f]{12}$`) и не
  подставлять его в conninfo через `format`; передавать параметры
  подключения отдельными аргументами и проверять допустимые значения.
  `dblink` должен быть доступен только платформенным ролям.


