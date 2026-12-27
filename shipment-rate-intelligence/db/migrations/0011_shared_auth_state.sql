BEGIN;
CREATE TABLE auth_revocations (jti text PRIMARY KEY, expires_at timestamptz NOT NULL);
CREATE TABLE auth_attempts (key_hash text PRIMARY KEY, attempts integer NOT NULL, window_start timestamptz NOT NULL);
REVOKE ALL ON auth_revocations,auth_attempts FROM PUBLIC;
CREATE FUNCTION auth_session_revoked(p_jti text) RETURNS boolean AS $$
  SELECT EXISTS(SELECT 1 FROM auth_revocations WHERE jti=p_jti AND expires_at>now());
$$ LANGUAGE sql SECURITY DEFINER SET search_path=public;
CREATE FUNCTION auth_revoke_session(p_jti text,p_exp bigint) RETURNS void AS $$
  DELETE FROM auth_revocations WHERE expires_at<=now();
  INSERT INTO auth_revocations VALUES(p_jti,to_timestamp(p_exp)) ON CONFLICT(jti) DO NOTHING;
$$ LANGUAGE sql SECURITY DEFINER SET search_path=public;
CREATE FUNCTION auth_attempt(p_key text,p_record boolean,p_limit integer) RETURNS integer AS $$
DECLARE n integer; started timestamptz;
BEGIN
  IF p_record THEN
    INSERT INTO auth_attempts VALUES(p_key,1,now()) ON CONFLICT(key_hash) DO UPDATE SET
      attempts=CASE WHEN auth_attempts.window_start<=now()-interval '15 minutes' THEN 1 ELSE auth_attempts.attempts+1 END,
      window_start=CASE WHEN auth_attempts.window_start<=now()-interval '15 minutes' THEN now() ELSE auth_attempts.window_start END;
    DELETE FROM auth_attempts WHERE window_start<=now()-interval '1 day';
  END IF;
  SELECT attempts,window_start INTO n,started FROM auth_attempts WHERE key_hash=p_key;
  IF n>=p_limit AND started>now()-interval '15 minutes' THEN
    RETURN greatest(1,ceil(extract(epoch FROM (started+interval '15 minutes'-now()))::integer));
  END IF;
  RETURN 0;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path=public;
CREATE FUNCTION auth_clear_attempt(p_key text) RETURNS void AS $$
  DELETE FROM auth_attempts WHERE key_hash=p_key;
$$ LANGUAGE sql SECURITY DEFINER SET search_path=public;
REVOKE EXECUTE ON FUNCTION auth_session_revoked(text),auth_revoke_session(text,bigint),auth_attempt(text,boolean,integer),auth_clear_attempt(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION auth_session_revoked(text),auth_revoke_session(text,bigint),auth_attempt(text,boolean,integer),auth_clear_attempt(text) TO app_user;
COMMIT;
