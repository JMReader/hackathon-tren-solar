-- Issue #36: nombre visible del autor y metadatos del logro para el portfolio.
ALTER TABLE public.author_profiles
    ADD COLUMN IF NOT EXISTS display_name TEXT;

ALTER TABLE public.achievements
    ADD COLUMN IF NOT EXISTS suggested_title TEXT;

ALTER TABLE public.achievements
    ADD COLUMN IF NOT EXISTS occurred_on TEXT;
