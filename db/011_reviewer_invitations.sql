CREATE TABLE reviewer_invitation (
  tenant_id text NOT NULL, username text NOT NULL, issued_by text NOT NULL,
  code_hash text NOT NULL UNIQUE, expires_at timestamptz NOT NULL,
  PRIMARY KEY (tenant_id, username),
  FOREIGN KEY (tenant_id,issued_by) REFERENCES membership
);
ALTER TABLE reviewer_invitation ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_boundary ON reviewer_invitation
  USING (tenant_id=current_setting('rt.tenant',true));

-- The runtime cannot insert arbitrary accounts or choose a tenant or role.
-- Delete, account creation and audit commit as one transaction.
CREATE FUNCTION redeem_reviewer(p_name text, p_code text, p_hash text)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE target text;
BEGIN
  DELETE FROM public.reviewer_invitation AS i
  WHERE i.username=p_name AND i.code_hash=encode(sha256(convert_to(p_code,'UTF8')),'hex')
    AND i.expires_at>clock_timestamp()
    AND EXISTS (SELECT 1 FROM public.membership m
                WHERE m.tenant_id=i.tenant_id AND m.actor_id=i.issued_by
                  AND m.active AND m.role='admin')
  RETURNING i.tenant_id INTO target;
  IF target IS NULL THEN RETURN false; END IF;
  INSERT INTO public.membership(tenant_id,actor_id,role) VALUES(target,p_name,'reviewer');
  INSERT INTO public.local_account(username,tenant_id,actor_id,password_hash)
    VALUES(p_name,target,p_name,p_hash);
  INSERT INTO public.admin_history(tenant_id,actor,action,target)
    VALUES(target,p_name,'reviewer_joined',p_name);
  RETURN true;
END $$;
REVOKE ALL ON FUNCTION redeem_reviewer(text,text,text) FROM PUBLIC;
