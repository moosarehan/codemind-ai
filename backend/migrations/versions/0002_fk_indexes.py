"""Index foreign-key columns used by cascading deletes and lookups.

SQLite checks child tables on every parent delete when foreign keys are enforced; without these
indexes snapshot cleanup scans whole tables and holds the write lock longer than necessary.

Revision ID: 0002_fk_indexes
Revises: 0001_initial
"""
from alembic import op

revision = "0002_fk_indexes"
down_revision = "0001_initial"
branch_labels = None
depends_on = None

INDEXES = [
    ("ix_documents_file_id", "documents", ["file_id"]),
    ("ix_chunks_document_id", "chunks", ["document_id"]),
    ("ix_chunks_parent_chunk_id", "chunks", ["parent_chunk_id"]),
    ("ix_chunks_snapshot_commit", "chunks", ["snapshot_id", "commit_sha"]),
    ("ix_repositories_credential_id", "repositories", ["credential_id"]),
    ("ix_conversations_workspace_id", "conversations", ["workspace_id"]),
    ("ix_symbols_snapshot_file", "symbols", ["snapshot_id", "file_path"]),
    ("ix_edges_snapshot_rel", "dependency_edges", ["snapshot_id", "relationship_type"]),
    ("ix_commit_file_changes_path", "commit_file_changes", ["path"]),
]


def upgrade() -> None:
    for name, table, cols in INDEXES:
        op.create_index(name, table, cols, if_not_exists=True)


def downgrade() -> None:
    for name, table, _ in INDEXES:
        op.drop_index(name, table_name=table, if_exists=True)
