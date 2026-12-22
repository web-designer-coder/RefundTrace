CREATE INDEX tenant_stream_cursor ON audit_entry (tenant_id, id) INCLUDE (case_id);
