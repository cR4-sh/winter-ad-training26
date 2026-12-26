SET LOCAL ROLE postgres;
CREATE SCHEMA platform AUTHORIZATION postgres;
CREATE TYPE platform.entry_state AS ENUM ('fresh', 'expired');
CREATE TABLE platform.audit_log (
    id serial PRIMARY KEY, event text NOT NULL,
    state platform.entry_state NOT NULL DEFAULT 'fresh',
    created_at timestamptz NOT NULL DEFAULT now()
);
INSERT INTO platform.audit_log(event) VALUES ('tenant created');
GRANT USAGE ON SCHEMA platform TO PUBLIC;

CREATE FUNCTION platform.read_rows(query text) RETURNS SETOF text LANGUAGE plpgsql AS $$
DECLARE r record;
BEGIN
    FOR r IN EXECUTE query LOOP
        RETURN NEXT row_to_json(r)::text;
    END LOOP;
END $$;

CREATE SCHEMA private AUTHORIZATION {tenant};
REVOKE CONNECT ON DATABASE {tenant} FROM PUBLIC;
GRANT CONNECT ON DATABASE {tenant} TO platform_reader;
ALTER DATABASE {tenant} SET search_path = "$user", public, platform;
