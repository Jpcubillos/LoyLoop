from django.db import migrations


def prepare_logo_bucket(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return
    with schema_editor.connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass('storage.buckets'), to_regclass('storage.objects')")
        if None in cursor.fetchone():
            return
        cursor.execute(
            """INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
               VALUES (%s, %s, TRUE, %s, %s)
               ON CONFLICT (id) DO NOTHING""",
            ['business-logos', 'business-logos', 2097152, ['image/jpeg', 'image/png', 'image/webp']],
        )
        cursor.execute("""
            CREATE FUNCTION public.loyloop_can_write_business_logo(object_name text)
            RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER
            SET search_path = pg_catalog
            AS $fn$
              SELECT EXISTS (
                SELECT 1 FROM public.businesses AS business
                WHERE object_name = business.id::text || '/logo'
                  AND (NOT business.mfa_required OR auth.jwt()->>'aal' = 'aal2')
                  AND NOT EXISTS (
                    SELECT 1 FROM public.app_users AS account
                    WHERE account.auth_user_id = auth.uid() AND NOT account.active
                  )
                  AND (business.owner_user_id = auth.uid() OR EXISTS (
                    SELECT 1 FROM public.app_users AS account
                    WHERE account.auth_user_id = auth.uid() AND account.active
                      AND account.business_id = business.id
                      AND account.account_type = 'business' AND account.business_role = 'owner'
                  ))
              )
            $fn$;
            REVOKE ALL ON FUNCTION public.loyloop_can_write_business_logo(text) FROM PUBLIC;
            GRANT EXECUTE ON FUNCTION public.loyloop_can_write_business_logo(text) TO authenticated;

            CREATE POLICY loyloop_logo_owner_read ON storage.objects FOR SELECT TO authenticated
            USING (bucket_id = 'business-logos' AND public.loyloop_can_write_business_logo(name));

            CREATE POLICY loyloop_logo_owner_create ON storage.objects FOR INSERT TO authenticated
            WITH CHECK (bucket_id = 'business-logos' AND public.loyloop_can_write_business_logo(name));

            CREATE POLICY loyloop_logo_owner_replace ON storage.objects FOR UPDATE TO authenticated
            USING (bucket_id = 'business-logos' AND public.loyloop_can_write_business_logo(name))
            WITH CHECK (bucket_id = 'business-logos' AND public.loyloop_can_write_business_logo(name));
        """)


def retain_bucket_without_writer(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return
    with schema_editor.connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass('storage.objects')")
        if cursor.fetchone()[0] is None:
            return
        cursor.execute("""
            DROP POLICY IF EXISTS loyloop_logo_owner_replace ON storage.objects;
            DROP POLICY IF EXISTS loyloop_logo_owner_create ON storage.objects;
            DROP POLICY IF EXISTS loyloop_logo_owner_read ON storage.objects;
            DROP FUNCTION IF EXISTS public.loyloop_can_write_business_logo(text);
        """)


class Migration(migrations.Migration):
    dependencies = [('loyalty', '0017_mission_foreign_keys')]
    operations = [migrations.RunPython(prepare_logo_bucket, retain_bucket_without_writer)]
