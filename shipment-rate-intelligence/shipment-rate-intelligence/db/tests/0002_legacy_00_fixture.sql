-- Legacy fixture: run after 0001 and before 0002.
INSERT INTO organizations (id, name, slug, base_currency) VALUES
  ('eeeeeeee-0000-0000-0000-000000000005', 'Legacy Org', 'legacy-org', 'PKR');
INSERT INTO users (id, org_id, email, password_hash, full_name, role) VALUES
  ('eeeeeeee-1111-0000-0000-000000000005', 'eeeeeeee-0000-0000-0000-000000000005', 'legacy@example.com', 'x', 'Legacy Owner', 'owner');
INSERT INTO parties (id, org_id, name, party_types) VALUES
  ('eeeeeeee-2222-0000-0000-000000000005', 'eeeeeeee-0000-0000-0000-000000000005', 'Legacy Client', ARRAY['client']);
INSERT INTO jobs (id, org_id, job_number, client_id, mode, origin, destination, status) VALUES
  ('eeeeeeee-3333-0000-0000-000000000005', 'eeeeeeee-0000-0000-0000-000000000005', 'LEGACY-1', 'eeeeeeee-2222-0000-0000-000000000005', 'sea', 'PKKHI', 'AEJEA', 'open'),
  ('eeeeeeee-3333-0000-0000-000000000006', 'eeeeeeee-0000-0000-0000-000000000005', 'LEGACY-2', 'eeeeeeee-2222-0000-0000-000000000005', 'sea', 'PKKHI', 'AEJEA', 'invoiced');
INSERT INTO milestone_types (id, org_id, code, name, sequence)
VALUES ('eeeeeeee-4444-0000-0000-000000000005', 'eeeeeeee-0000-0000-0000-000000000005', 'PICKUP', 'Cargo picked up', 10);
INSERT INTO job_milestones (org_id, job_id, milestone_type_id, occurred_at, source, notes)
VALUES ('eeeeeeee-0000-0000-0000-000000000005', 'eeeeeeee-3333-0000-0000-000000000005',
  'eeeeeeee-4444-0000-0000-000000000005', '2026-01-05', 'api', 'legacy milestone');
