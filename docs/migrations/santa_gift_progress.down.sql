-- Destructive rollback is permitted ONLY for an empty table, after stopping writers.
-- Run in one explicit transaction. Do not use CASCADE or delete existing marks.
SET LOCAL lock_timeout = '3s';
SET LOCAL statement_timeout = '30s';
DO $rollback$
BEGIN
    LOCK TABLE public.santa_gift_progress IN ACCESS EXCLUSIVE MODE;
    IF EXISTS (SELECT 1 FROM public.santa_gift_progress) THEN
        RAISE EXCEPTION 'santa_gift_progress is not empty; retain data';
    END IF;
    DROP TABLE public.santa_gift_progress RESTRICT;
END;
$rollback$;
