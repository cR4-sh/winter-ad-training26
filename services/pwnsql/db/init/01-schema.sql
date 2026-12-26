\getenv app_password APP_PASSWORD
\getenv reader_password READER_PASSWORD
CREATE ROLE app LOGIN SUPERUSER PASSWORD :'app_password';
CREATE ROLE platform_reader LOGIN PASSWORD :'reader_password';
ALTER ROLE platform_reader SET default_transaction_read_only = on;
ALTER ROLE platform_reader SET statement_timeout = '5s';
CREATE ROLE tenants NOLOGIN;
REVOKE CONNECT ON DATABASE postgres, template1 FROM PUBLIC;
CREATE DATABASE control OWNER app;
\connect control

SET ROLE app;
CREATE TABLE users (
    id serial PRIMARY KEY, username text UNIQUE NOT NULL, password_hash text NOT NULL
);
CREATE TABLE tenants (
    id serial PRIMARY KEY, user_id int UNIQUE NOT NULL REFERENCES users,
    db_user text UNIQUE NOT NULL, database text UNIQUE NOT NULL,
    cert_pem text NOT NULL, key_pem text NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE certificates (
    tenant_id int NOT NULL REFERENCES tenants, cn text NOT NULL, serial text PRIMARY KEY,
    revoked timestamptz
);
RESET ROLE;

CREATE SCHEMA extensions;
CREATE EXTENSION dblink SCHEMA extensions;
REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA extensions FROM PUBLIC;

CREATE SCHEMA platform;
CREATE TABLE platform.secrets (username text PRIMARY KEY, password text NOT NULL);
INSERT INTO platform.secrets VALUES ('platform_reader', :'reader_password');
GRANT USAGE ON SCHEMA platform TO PUBLIC;

CREATE FUNCTION platform.tenant_query(p_database text, p_sql text) RETURNS SETOF text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE conn text;
BEGIN
    IF p_database !~ 't_[0-9a-f]{12}' THEN
        RAISE EXCEPTION 'Unknown database';
    END IF;
    SELECT format('user=platform_reader password=''%s'' dbname=%s',
                  regexp_replace(password, $re$(['\\])$re$, $sub$\\\1$sub$, 'g'), p_database)
        INTO conn FROM platform.secrets WHERE username = 'platform_reader';
    RETURN QUERY SELECT * FROM extensions.dblink(conn,
        format('SELECT * FROM platform.read_rows(%L)', p_sql)) AS result(line text);
END $$;
GRANT EXECUTE ON FUNCTION platform.tenant_query(text, text) TO PUBLIC;
