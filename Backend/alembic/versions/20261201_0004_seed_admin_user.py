"""Seed or promote the admin user named by ADMIN_SEED_EMAIL / ADMIN_SEED_PASSWORD.

Revision ID: 20261201_0004
Revises: 20261201_0003
Create Date: 2026-12-01 16:02:00+00:00
"""
import os
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "20261201_0004"
down_revision: Union[str, Sequence[str], None] = "20261201_0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None



def _require_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(
            f"{name} must be set to run this migration (no default is provided on purpose)."
        )
    return value


def upgrade() -> None:
    admin_email = _require_env("ADMIN_SEED_EMAIL")
    admin_password = _require_env("ADMIN_SEED_PASSWORD")
    if len(admin_password) < 12:
        raise RuntimeError("ADMIN_SEED_PASSWORD must be at least 12 characters.")

    bind = op.get_bind()
    bind.execute(
        sa.text("SELECT set_config('app.admin_email', :email, true), set_config('app.admin_pw', :pw, true)"),
        {"email": admin_email, "pw": admin_password},
    )
    bind.execute(
        sa.text(
            """
            DO $$
            DECLARE
                v_email text := current_setting('app.admin_email');
                v_password text := current_setting('app.admin_pw');
                v_user_id uuid;
                v_pw_hash text;
            BEGIN
                -- Ensure pgcrypto is available (Supabase installs extensions in extensions schema or public)
                IF EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = 'extensions') THEN
                    PERFORM set_config('search_path', 'public,extensions,auth', true);
                END IF;

                v_pw_hash := crypt(v_password, gen_salt('bf'));

                SELECT id INTO v_user_id
                FROM auth.users
                WHERE email = v_email
                LIMIT 1;

                IF v_user_id IS NULL THEN
                    v_user_id := gen_random_uuid();
                    INSERT INTO auth.users (
                        id,
                        instance_id,
                        aud,
                        role,
                        email,
                        encrypted_password,
                        email_confirmed_at,
                        raw_app_meta_data,
                        raw_user_meta_data,
                        created_at,
                        updated_at,
                        confirmation_token,
                        recovery_token,
                        email_change_token_new,
                        email_change
                    ) VALUES (
                        v_user_id,
                        '00000000-0000-0000-0000-000000000000',
                        'authenticated',
                        'authenticated',
                        v_email,
                        v_pw_hash,
                        now(),
                        '{"provider":"email","providers":["email"]}'::jsonb,
                        '{"display_name":"Admin"}'::jsonb,
                        now(),
                        now(),
                        '',
                        '',
                        '',
                        ''
                    );
                ELSE
                    UPDATE auth.users
                    SET encrypted_password = v_pw_hash,
                        email_confirmed_at = COALESCE(email_confirmed_at, now()),
                        updated_at = now()
                    WHERE id = v_user_id;
                END IF;

                IF NOT EXISTS (
                    SELECT 1
                    FROM auth.identities
                    WHERE user_id = v_user_id AND provider = 'email'
                ) THEN
                    INSERT INTO auth.identities (
                        id,
                        user_id,
                        identity_data,
                        provider,
                        provider_id,
                        last_sign_in_at,
                        created_at,
                        updated_at
                    ) VALUES (
                        gen_random_uuid(),
                        v_user_id,
                        jsonb_build_object('sub', v_user_id::text, 'email', v_email),
                        'email',
                        v_user_id::text,
                        now(),
                        now(),
                        now()
                    );
                END IF;

                INSERT INTO public.profiles (id, display_name, role, trust_score, is_banned)
                VALUES (v_user_id, 'Admin', 'admin', 1.0, false)
                ON CONFLICT (id) DO UPDATE
                SET role = 'admin',
                    is_banned = false;
            END $$;
            """
        )
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text(
            """
            UPDATE public.profiles p
            SET role = 'driver'
            FROM auth.users u
            WHERE p.id = u.id AND u.email = :admin_email;
            """
        ),
        {"admin_email": _require_env("ADMIN_SEED_EMAIL")},
    )
