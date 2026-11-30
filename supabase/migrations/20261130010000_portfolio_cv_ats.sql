-- Issue #40: CV en formato ATS. Snapshot aprobado por la persona y fecha de
-- aprobación; GET /p/{slug}/cv sólo sirve el PDF ATS generado si ambos existen.
ALTER TABLE public.portfolios
    ADD COLUMN IF NOT EXISTS cv_ats_snapshot TEXT;

ALTER TABLE public.portfolios
    ADD COLUMN IF NOT EXISTS cv_ats_approved_at TEXT;
