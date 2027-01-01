-- No grants or shared resources. A change of active projection invalidates the corridor.
BEGIN;
CREATE TABLE IF NOT EXISTS panky_confirmation_routes (
  route_id uuid PRIMARY KEY,
  release_id uuid NOT NULL REFERENCES panky_policy_releases(release_id),
  process text NOT NULL CHECK (process IN ('adjustment_validated','evidence_received','deliverable_ready',
                                            'exception_resolved','period_closed')),
  entity text NOT NULL CHECK (entity ~ '^[A-Z][A-Z0-9_-]{1,23}$'),
  binding jsonb NOT NULL CHECK (jsonb_typeof(binding)='object'),
  scope_hash char(64) NOT NULL,
  state text NOT NULL CHECK (state IN ('offered','active','rejected','revoked')),
  created_at timestamptz NOT NULL DEFAULT now(),
  valid_until timestamptz NOT NULL,
  CHECK(valid_until>created_at AND valid_until<=created_at+INTERVAL '90 days')
);
CREATE INDEX IF NOT EXISTS panky_confirmation_active_routes
  ON panky_confirmation_routes(release_id,state,valid_until);
CREATE TABLE IF NOT EXISTS panky_confirmations (
  request_id uuid PRIMARY KEY,
  route_id uuid NOT NULL REFERENCES panky_confirmation_routes(route_id),
  case_ref text NOT NULL CHECK (case_ref ~ '^[0-9a-f]{16,32}$'),
  as_of date NOT NULL,
  due timestamptz NOT NULL,
  state text NOT NULL CHECK (state IN ('pending','responded','withdrawn')),
  created_at timestamptz NOT NULL DEFAULT now(),
  responded_at timestamptz,
  valid_until timestamptz,
  response text CHECK (response IN ('confirmed','partial','not_confirmed','declined')),
  answered_by text CHECK (answered_by IN ('reviewer','alternate')),
  acknowledged_at timestamptz,
  CHECK(due>created_at),
  CHECK((state='responded' AND response IS NOT NULL AND responded_at IS NOT NULL
         AND valid_until IS NOT NULL AND valid_until>responded_at AND answered_by IS NOT NULL)
     OR (state<>'responded' AND response IS NULL AND responded_at IS NULL
         AND valid_until IS NULL AND answered_by IS NULL AND acknowledged_at IS NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS panky_confirmation_one_request
  ON panky_confirmations(route_id,case_ref,as_of) WHERE state<>'withdrawn';
CREATE TABLE IF NOT EXISTS panky_confirmation_events (
  operation_id uuid PRIMARY KEY,
  actor_id text NOT NULL REFERENCES panky_actors(actor_id),
  route_id uuid NOT NULL REFERENCES panky_confirmation_routes(route_id),
  request_id uuid REFERENCES panky_confirmations(request_id),
  action text NOT NULL CHECK (action IN ('offer','authorize','reject','revoke','ask','respond','withdraw','acknowledge')),
  fingerprint char(64) NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
COMMIT;
