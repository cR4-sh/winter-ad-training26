DO $$
BEGIN
    UPDATE platform.audit_log SET state = 'expired' WHERE created_at < now() - interval '1 day';
    DELETE FROM platform.audit_log WHERE state = 'expired';
END $$;
