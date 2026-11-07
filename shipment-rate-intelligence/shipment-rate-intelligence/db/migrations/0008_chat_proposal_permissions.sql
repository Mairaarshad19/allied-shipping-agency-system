BEGIN;

GRANT UPDATE (status, decided_by, decided_at, result, error) ON chat_proposals TO app_user;
GRANT INSERT ON reminders TO app_user;
GRANT EXECUTE ON FUNCTION
  reminder_condition_active(uuid, uuid, text, timestamptz),
  reminder_condition_active_documents(uuid, uuid, text, timestamptz),
  reminder_condition_active_base(uuid, uuid, text, timestamptz),
  evaluate_reminders_documents(uuid, timestamptz),
  evaluate_reminders_base(uuid, timestamptz)
TO app_user;

COMMIT;
