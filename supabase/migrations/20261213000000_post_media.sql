-- El orden de los adjuntos pertenece a cada versión del logro o borrador.
-- NULL conserva las filas anteriores, que usan únicamente photo_id.
ALTER TABLE public.achievements ADD COLUMN IF NOT EXISTS media_ids TEXT[];
ALTER TABLE public.drafts ADD COLUMN IF NOT EXISTS media_ids TEXT[];
