"""Expand document review and temporal governance. Retain legacy relationships."""
from alembic import op

revision = "0003_temporal_evidence"
down_revision = "0002_document_supersession"
branch_labels = None
depends_on = None


def upgrade():
    # Both historical 0002 shapes exist. Constraint names and insertion-time
    # defaults differ. Verify the structure they must actually have in common.
    op.execute("""
    DO $$ DECLARE cols TEXT[]; BEGIN
      SELECT array_agg(a.attname || '/' || format_type(a.atttypid,a.atttypmod)
                       || '/' || a.attnotnull::text ORDER BY a.attname) INTO cols
      FROM pg_attribute a WHERE a.attrelid='document_supersessions'::regclass
        AND a.attnum>0 AND NOT a.attisdropped;
      IF cols IS DISTINCT FROM ARRAY['created_at/timestamp with time zone/true',
        'effective_at/timestamp with time zone/false','id/uuid/true','newer_document_id/uuid/true',
        'older_document_id/uuid/true','provenance/character varying(64)/true','reason/text/false']
      OR NOT EXISTS (SELECT FROM pg_constraint WHERE conrelid='document_supersessions'::regclass
        AND pg_get_constraintdef(oid)='UNIQUE (older_document_id, newer_document_id)')
      OR NOT EXISTS (SELECT FROM pg_constraint WHERE conrelid='document_supersessions'::regclass
        AND pg_get_constraintdef(oid)='PRIMARY KEY (id)')
      OR (SELECT count(*) FROM pg_constraint WHERE conrelid='document_supersessions'::regclass
          AND contype='f' AND confrelid='documents'::regclass AND confdeltype='c'
          AND pg_get_constraintdef(oid) IN ('FOREIGN KEY (older_document_id) REFERENCES documents(id) ON DELETE CASCADE',
            'FOREIGN KEY (newer_document_id) REFERENCES documents(id) ON DELETE CASCADE')) <> 2
      OR (SELECT count(*) FROM pg_index i JOIN pg_class ix ON ix.oid=i.indexrelid
            JOIN pg_am am ON am.oid=ix.relam JOIN pg_attribute a
              ON a.attrelid=i.indrelid AND a.attnum=i.indkey[0]
            WHERE i.indrelid='document_supersessions'::regclass AND i.indisvalid AND i.indisready
              AND am.amname='btree' AND i.indnkeyatts=1 AND i.indpred IS NULL
              AND ix.relname='ix_document_supersessions_'||a.attname
              AND a.attname IN ('older_document_id','newer_document_id')) <> 2
      THEN RAISE EXCEPTION 'incompatible supersession schema before 0003'; END IF;
    END $$""")
    op.execute("""ALTER TABLE documents
        ADD COLUMN replacement_only boolean NOT NULL DEFAULT false,
        ADD COLUMN series_key varchar(160), ADD COLUMN version_number integer,
        ADD COLUMN jurisdiction varchar(120), ADD COLUMN election_type varchar(120),
        ADD COLUMN fact_key varchar(160), ADD COLUMN fact_value varchar(255),
        ADD COLUMN effective_from timestamptz, ADD COLUMN effective_until timestamptz,
        ADD COLUMN reviewed_at timestamptz, ADD COLUMN reviewed_by uuid REFERENCES users(id),
        ADD CONSTRAINT uq_document_series_version UNIQUE(source_id,series_key,version_number),
        ADD CONSTRAINT ck_documents_positive_version CHECK(version_number IS NULL OR version_number>0),
        ADD CONSTRAINT ck_documents_valid_period CHECK(effective_until>effective_from),
        ADD CONSTRAINT ck_documents_review_actor CHECK((reviewed_at IS NULL)=(reviewed_by IS NULL))""")
    op.execute("""ALTER TABLE document_supersessions
        ADD COLUMN approved_at timestamptz, ADD COLUMN approved_by uuid REFERENCES users(id),
        ADD COLUMN withdrawn_at timestamptz, ADD COLUMN dismissed_at timestamptz, ADD COLUMN legacy_hold boolean NOT NULL DEFAULT true,
        ADD CONSTRAINT ck_supersession_distinct CHECK(legacy_hold OR older_document_id<>newer_document_id),
        ADD CONSTRAINT ck_supersession_approval CHECK((approved_at IS NULL)=(approved_by IS NULL)),
        ADD CONSTRAINT ck_supersession_withdrawal CHECK(withdrawn_at IS NULL OR
            (approved_at IS NOT NULL AND withdrawn_at>=approved_at))""")
    op.execute("ALTER TABLE document_supersessions ALTER COLUMN legacy_hold SET DEFAULT false")
    op.create_index("ix_document_claim_scope","documents",["jurisdiction","election_type","fact_key"])
    op.create_index("ix_documents_reviewed_by", "documents", ["reviewed_by"])
    op.create_index("ix_document_supersessions_approved_by", "document_supersessions", ["approved_by"])
    for endpoint in ("older", "newer"):
        op.execute(f"CREATE UNIQUE INDEX uq_live_edge_{endpoint} ON document_supersessions({endpoint}_document_id) "
                   "WHERE approved_at IS NOT NULL AND withdrawn_at IS NULL")
    op.execute("""CREATE INDEX ix_documents_qa_fts ON documents USING gin
        ((setweight(to_tsvector('simple'::regconfig, coalesce(title,'')), 'A') ||
          setweight(to_tsvector('simple'::regconfig, coalesce(text_content,'')), 'B')))""")
    op.execute("""CREATE FUNCTION guard_document_edge() RETURNS trigger LANGUAGE plpgsql AS $$
      DECLARE older documents%ROWTYPE; newer documents%ROWTYPE;
      BEGIN
        IF TG_OP='INSERT' AND NEW.legacy_hold THEN RAISE EXCEPTION 'reserved legacy marker'; END IF;
        IF TG_OP='UPDATE' AND OLD.legacy_hold<>NEW.legacy_hold THEN RAISE EXCEPTION 'immutable legacy marker'; END IF;
        IF NEW.dismissed_at IS NOT NULL THEN
          IF TG_OP<>'UPDATE' OR OLD.approved_at IS NOT NULL OR
             (to_jsonb(NEW)-'dismissed_at') IS DISTINCT FROM (to_jsonb(OLD)-'dismissed_at')
             OR (OLD.dismissed_at IS NOT NULL AND OLD.dismissed_at<>NEW.dismissed_at)
          THEN RAISE EXCEPTION 'invalid dismissal'; END IF;
          RETURN NEW;
        END IF;
        IF TG_OP='UPDATE' AND OLD.dismissed_at IS NOT NULL THEN RAISE EXCEPTION 'dismissal is final'; END IF;
        IF TG_OP='UPDATE' AND OLD.approved_at IS NOT NULL AND
           (NEW.older_document_id,NEW.newer_document_id,NEW.effective_at,NEW.approved_at,
            NEW.approved_by,NEW.reason,NEW.provenance,NEW.created_at) IS DISTINCT FROM
           (OLD.older_document_id,OLD.newer_document_id,OLD.effective_at,OLD.approved_at,
            OLD.approved_by,OLD.reason,OLD.provenance,OLD.created_at)
        THEN RAISE EXCEPTION 'reviewed correction is immutable'; END IF;
        IF TG_OP='UPDATE' AND OLD.withdrawn_at IS NOT NULL AND NEW.withdrawn_at IS DISTINCT FROM OLD.withdrawn_at
        THEN RAISE EXCEPTION 'withdrawal is final'; END IF;
        SELECT * INTO STRICT older FROM documents WHERE id=NEW.older_document_id;
        SELECT * INTO STRICT newer FROM documents WHERE id=NEW.newer_document_id;
        PERFORM id FROM sources WHERE id=older.source_id FOR UPDATE;
        IF older.source_id IS NULL OR older.series_key IS NULL OR older.jurisdiction IS NULL OR older.election_type IS NULL
           OR (older.source_id,older.series_key,older.jurisdiction,older.election_type,older.fact_key)
             IS DISTINCT FROM (newer.source_id,newer.series_key,newer.jurisdiction,newer.election_type,newer.fact_key)
           OR older.version_number IS NULL OR newer.version_number IS NULL OR older.version_number>=newer.version_number
           OR NEW.effective_at IS NULL OR NEW.effective_at<older.effective_from
           OR (newer.effective_from IS NOT NULL AND NEW.effective_at<>newer.effective_from)
        THEN RAISE EXCEPTION 'invalid correction scope or ordering'; END IF;
        IF NEW.approved_at IS NOT NULL AND (NEW.approved_at<NEW.created_at OR
           NOT EXISTS (SELECT FROM users WHERE id=NEW.approved_by AND status='active' AND role IN ('reviewer','admin')) OR
           NOT EXISTS (SELECT FROM sources WHERE id=older.source_id AND is_enabled AND approved_at<=NEW.approved_at) OR
           older.reviewed_by IS NULL OR newer.reviewed_by IS NULL OR
           NOT older.is_public OR NOT newer.is_public OR NEW.approved_at<older.reviewed_at
           OR NEW.approved_at<newer.reviewed_at OR NEW.reason IS NULL OR
           EXISTS (SELECT FROM document_supersessions e WHERE e.approved_at IS NOT NULL AND e.withdrawn_at IS NULL AND
             ((e.newer_document_id=older.id AND e.effective_at>NEW.effective_at) OR
              (e.older_document_id=newer.id AND e.effective_at<NEW.effective_at))))
        THEN RAISE EXCEPTION 'invalid correction review or effective order'; END IF;
        IF NEW.withdrawn_at IS NOT NULL AND EXISTS (
           SELECT FROM document_supersessions WHERE older_document_id=newer.id
           AND approved_at IS NOT NULL AND withdrawn_at IS NULL)
        THEN RAISE EXCEPTION 'resolve dependent replacement before withdrawal'; END IF;
        RETURN NEW;
      END $$""")
    op.execute("""CREATE TRIGGER guard_document_edge BEFORE INSERT OR UPDATE ON document_supersessions
               FOR EACH ROW EXECUTE FUNCTION guard_document_edge()""")
    op.execute("""CREATE FUNCTION retain_document_edge() RETURNS trigger LANGUAGE plpgsql AS $$
      BEGIN RAISE EXCEPTION 'preserve correction history; use a reviewed decision'; END $$""")
    op.execute("CREATE TRIGGER retain_document_edge BEFORE DELETE ON document_supersessions "
               "FOR EACH ROW EXECUTE FUNCTION retain_document_edge()")
    op.execute("""CREATE FUNCTION protect_reviewed_version() RETURNS trigger LANGUAGE plpgsql AS $$
      BEGIN
        IF OLD.reviewed_at IS NOT NULL AND (to_jsonb(NEW) - 'is_public') IS DISTINCT FROM (to_jsonb(OLD) - 'is_public')
        THEN RAISE EXCEPTION 'reviewed version is immutable'; END IF;
        RETURN NEW;
      END $$""")
    op.execute("CREATE TRIGGER protect_reviewed_version BEFORE UPDATE ON documents FOR EACH ROW EXECUTE FUNCTION protect_reviewed_version()")


def downgrade():
    raise RuntimeError("Temporal decisions would be lost. Restore a verified pre-upgrade backup with compatible readers.")
