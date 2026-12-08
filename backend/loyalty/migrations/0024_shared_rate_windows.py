from django.db import migrations


SQL = """
CREATE TABLE public.api_rate_windows (
    bucket varchar(64) NOT NULL,
    window_start bigint NOT NULL,
    expires_at bigint NOT NULL,
    hits integer NOT NULL CHECK (hits > 0),
    PRIMARY KEY (bucket, window_start)
);
CREATE INDEX api_rate_windows_expiration ON public.api_rate_windows (expires_at);
ALTER TABLE public.api_rate_windows ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.api_rate_windows FROM PUBLIC;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='anon') THEN
        REVOKE ALL ON public.api_rate_windows FROM anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='authenticated') THEN
        REVOKE ALL ON public.api_rate_windows FROM authenticated;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='loyloop_backend') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE ON public.api_rate_windows TO loyloop_backend;
        CREATE POLICY loyloop_django_runtime ON public.api_rate_windows TO loyloop_backend
            USING (true) WITH CHECK (true);
    END IF;
END
$$;
"""


class Migration(migrations.Migration):
    dependencies = [('loyalty', '0023_in_app_notices')]
    operations = [migrations.RunSQL(SQL, reverse_sql='DROP TABLE public.api_rate_windows;')]
