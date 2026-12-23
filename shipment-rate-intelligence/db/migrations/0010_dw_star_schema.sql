BEGIN;

CREATE SCHEMA dw;

CREATE TABLE dw.dim_date (
  date_id       integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  org_id        uuid NOT NULL REFERENCES public.organizations(id),
  date_key      integer NOT NULL,
  date          date NOT NULL,
  year          smallint NOT NULL,
  quarter       smallint NOT NULL CHECK (quarter BETWEEN 1 AND 4),
  month         smallint NOT NULL CHECK (month BETWEEN 1 AND 12),
  month_name    text NOT NULL,
  week          smallint NOT NULL CHECK (week BETWEEN 1 AND 53),
  day_of_week   smallint NOT NULL CHECK (day_of_week BETWEEN 1 AND 7),
  UNIQUE (org_id, date_key),
  UNIQUE (org_id, date_id),
  UNIQUE (org_id, date),
  CHECK (
    date_key = extract(year FROM date)::integer * 10000
            + extract(month FROM date)::integer * 100
            + extract(day FROM date)::integer
  )
);

CREATE TABLE dw.dim_client (
  client_key      integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  org_id          uuid NOT NULL REFERENCES public.organizations(id),
  source_party_id uuid,
  name            text NOT NULL,
  UNIQUE (org_id, client_key),
  UNIQUE (org_id, source_party_id)
);

CREATE TABLE dw.dim_shipper (
  shipper_key     integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  org_id          uuid NOT NULL REFERENCES public.organizations(id),
  source_party_id uuid,
  name            text NOT NULL,
  UNIQUE (org_id, shipper_key),
  UNIQUE (org_id, source_party_id)
);

CREATE TABLE dw.dim_shipping_line (
  shipping_line_key integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  org_id            uuid NOT NULL REFERENCES public.organizations(id),
  source_party_id   uuid,
  name              text NOT NULL,
  UNIQUE (org_id, shipping_line_key),
  UNIQUE (org_id, source_party_id)
);

CREATE TABLE dw.dim_destination (
  destination_key integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  org_id          uuid NOT NULL REFERENCES public.organizations(id),
  name            text NOT NULL,
  UNIQUE (org_id, destination_key),
  UNIQUE (org_id, name)
);

CREATE TABLE dw.fact_job_financials (
  fact_job_financials_key integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  org_id                  uuid NOT NULL REFERENCES public.organizations(id),
  source_job_id           uuid NOT NULL,
  job_number              text NOT NULL,
  date_key                integer NOT NULL,
  client_key              integer NOT NULL,
  shipper_key             integer NOT NULL,
  shipping_line_key       integer,
  destination_key         integer NOT NULL,
  container_count         integer NOT NULL CHECK (container_count >= 0),
  container_size          text,
  status_label            text NOT NULL,
  is_closed               boolean NOT NULL,
  receivable_pkr          numeric(18,2) NOT NULL,
  payable_pkr             numeric(18,2) NOT NULL,
  paid_in_pkr             numeric(18,2) NOT NULL,
  profit_pkr              numeric(18,2),
  profit_is_complete      boolean NOT NULL,
  UNIQUE (org_id, source_job_id),
  FOREIGN KEY (org_id, date_key) REFERENCES dw.dim_date (org_id, date_key),
  FOREIGN KEY (org_id, client_key) REFERENCES dw.dim_client (org_id, client_key),
  FOREIGN KEY (org_id, shipper_key) REFERENCES dw.dim_shipper (org_id, shipper_key),
  FOREIGN KEY (org_id, shipping_line_key) REFERENCES dw.dim_shipping_line (org_id, shipping_line_key),
  FOREIGN KEY (org_id, destination_key) REFERENCES dw.dim_destination (org_id, destination_key),
  CHECK (profit_is_complete OR profit_pkr IS NULL)
);

CREATE TABLE dw.fact_job_timeline (
  fact_job_timeline_key integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  org_id                uuid NOT NULL REFERENCES public.organizations(id),
  source_job_id         uuid NOT NULL,
  created_date_key      integer NOT NULL,
  closed_date_key       integer,
  days_open             integer NOT NULL CHECK (days_open >= 0),
  days_to_close         integer CHECK (days_to_close IS NULL OR days_to_close >= 0),
  status_label          text NOT NULL,
  UNIQUE (org_id, source_job_id),
  FOREIGN KEY (org_id, created_date_key) REFERENCES dw.dim_date (org_id, date_key),
  FOREIGN KEY (org_id, closed_date_key) REFERENCES dw.dim_date (org_id, date_key)
);

CREATE TABLE dw.etl_runs (
  id          integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  org_id      uuid REFERENCES public.organizations(id),
  started_at  timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz,
  rows_loaded jsonb NOT NULL DEFAULT '{}'::jsonb,
  status      text NOT NULL CHECK (status IN ('running', 'succeeded', 'failed')),
  error       text
);

CREATE INDEX fact_job_financials_org_idx ON dw.fact_job_financials (org_id, date_key);
CREATE INDEX fact_job_timeline_org_idx ON dw.fact_job_timeline (org_id, created_date_key);

COMMIT;
