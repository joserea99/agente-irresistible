-- 005_document_chunks_indexes.sql
-- document_chunks (~307 MB, embedding vector(3072)) solo tenía el índice de PK:
-- el sync y match_documents recorrían la tabla entera y agotaron el Disk IO
-- (caída del 7-8 dic 2026). Correr cada sentencia por separado en el SQL editor
-- (CONCURRENTLY no puede ir dentro de una transacción). Los tres pasos quedaron
-- aplicados en producción el 2026-12-08.

-- 1) Búsquedas/borrados por documento. YA APLICADO en producción el 2026-12-08.
CREATE INDEX CONCURRENTLY IF NOT EXISTS document_chunks_document_id_idx
    ON public.document_chunks (document_id);

-- 2) Índice vectorial. HNSW no admite vector de >2000 dims, así que se indexa
--    la expresión en halfvec (sin tocar la columna ni el código Python).
CREATE INDEX CONCURRENTLY IF NOT EXISTS document_chunks_embedding_hnsw_idx
    ON public.document_chunks
    USING hnsw ((embedding::halfvec(3072)) halfvec_cosine_ops);

-- 3) match_documents usa la misma expresión para que el planner tome el índice.
--    Misma firma y mismas columnas de salida que la versión anterior.
CREATE OR REPLACE FUNCTION public.match_documents(
    query_embedding vector, match_threshold double precision, match_count integer)
RETURNS TABLE(id uuid, content text, similarity double precision, document_id uuid)
LANGUAGE sql STABLE AS $$
    SELECT c.id, c.content,
           1 - (c.embedding::halfvec(3072) <=> query_embedding::halfvec(3072)) AS similarity,
           c.document_id
    FROM (
        SELECT * FROM public.document_chunks
        ORDER BY embedding::halfvec(3072) <=> query_embedding::halfvec(3072)
        LIMIT match_count
    ) c
    WHERE 1 - (c.embedding::halfvec(3072) <=> query_embedding::halfvec(3072)) > match_threshold;
$$;
