BEGIN;

ALTER TABLE parties
  DROP CONSTRAINT parties_party_types_allowed_check,
  ADD CONSTRAINT parties_party_types_check CHECK (
    cardinality(party_types) > 0
    AND party_types <@ ARRAY[
      'client', 'carrier', 'shipper', 'consignee', 'agent', 'supplier', 'shipping_line'
    ]::text[]
  ),
  ADD COLUMN IF NOT EXISTS notes text;

CREATE OR REPLACE FUNCTION evaluate_all_active_org_reminders(p_now timestamptz)
RETURNS integer AS $$
DECLARE
  org_row record;
  total_created integer := 0;
BEGIN
  FOR org_row IN
    SELECT o.id
    FROM organizations o
    WHERE EXISTS (
      SELECT 1 FROM users u WHERE u.org_id = o.id AND u.is_active
    )
  LOOP
    total_created := total_created + evaluate_reminders(org_row.id, p_now);
  END LOOP;
  RETURN total_created;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public;

REVOKE EXECUTE ON FUNCTION evaluate_all_active_org_reminders(timestamptz) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION evaluate_all_active_org_reminders(timestamptz) TO app_user;

COMMIT;
