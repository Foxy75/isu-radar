"""Phase 2 & 3 schema: entities, sentiment, embeddings, topics, alerts, search_vector.

Revision ID: 0002_phase2_3_schema
Revises: 0001_phase1_schema
Create Date: 2026-12-03 00:00:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects.postgresql import TSVECTOR

from alembic import op

revision = "0002_phase2_3_schema"
down_revision = "0001_phase1_schema"
branch_labels = None
depends_on = None


def _is_postgresql() -> bool:
    return op.get_bind().dialect.name == "postgresql"


def upgrade() -> None:
    is_pg = _is_postgresql()
    if is_pg:
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.add_column(
        "articles",
        sa.Column(
            "search_vector",
            TSVECTOR() if is_pg else sa.Text(),
            nullable=True,
        ),
    )
    if is_pg:
        op.create_index(
            "ix_articles_search_vector",
            "articles",
            ["search_vector"],
            postgresql_using="gin",
        )
        op.execute(
            """
            UPDATE articles
            SET search_vector = to_tsvector(
                'simple',
                coalesce(title, '') || ' ' || coalesce(body, '')
            )
            WHERE search_vector IS NULL;
            """
        )
        op.execute(
            """
            CREATE OR REPLACE FUNCTION articles_search_vector_update() RETURNS trigger AS $$
            BEGIN
                NEW.search_vector := to_tsvector(
                    'simple',
                    coalesce(NEW.title, '') || ' ' || coalesce(NEW.body, '')
                );
                RETURN NEW;
            END
            $$ LANGUAGE plpgsql;
            """
        )
        op.execute(
            """
            CREATE TRIGGER trg_articles_search_vector
            BEFORE INSERT OR UPDATE OF title, body ON articles
            FOR EACH ROW EXECUTE FUNCTION articles_search_vector_update();
            """
        )
    else:
        op.create_index("ix_articles_search_vector", "articles", ["search_vector"])

    op.create_table(
        "entities",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("canonical_name", sa.String(length=255), nullable=False),
        sa.Column("type", sa.String(length=32), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "canonical_name", "type", name="uq_entities_canonical_name_type"
        ),
    )

    op.create_table(
        "entity_aliases",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "entity_id",
            sa.Integer(),
            sa.ForeignKey("entities.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("alias", sa.String(length=255), nullable=False),
        sa.UniqueConstraint(
            "entity_id", "alias", name="uq_entity_aliases_entity_alias"
        ),
    )
    op.create_index("ix_entity_aliases_entity_id", "entity_aliases", ["entity_id"])
    op.create_index("ix_entity_aliases_alias", "entity_aliases", ["alias"])

    op.create_table(
        "article_entities",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "article_id",
            sa.Integer(),
            sa.ForeignKey("articles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "entity_id",
            sa.Integer(),
            sa.ForeignKey("entities.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("mention_text", sa.String(length=255), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("model_name", sa.String(length=255), nullable=True),
        sa.Column("model_version", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "article_id",
            "entity_id",
            "mention_text",
            name="uq_article_entities_article_entity_mention",
        ),
    )
    op.create_index(
        "ix_article_entities_article_id", "article_entities", ["article_id"]
    )
    op.create_index("ix_article_entities_entity_id", "article_entities", ["entity_id"])

    op.create_table(
        "article_sentiment",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "article_id",
            sa.Integer(),
            sa.ForeignKey("articles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("label", sa.String(length=32), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("model_name", sa.String(length=255), nullable=False),
        sa.Column("model_version", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("article_id", name="uq_article_sentiment_article_id"),
    )

    op.create_table(
        "article_embeddings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "article_id",
            sa.Integer(),
            sa.ForeignKey("articles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "vector",
            Vector(384) if is_pg else sa.JSON(),
            nullable=False,
        ),
        sa.Column("model_name", sa.String(length=255), nullable=False),
        sa.Column(
            "model_version", sa.String(length=64), nullable=False, server_default="v1"
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("article_id", name="uq_article_embeddings_article_id"),
    )

    op.create_table(
        "topics",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("label", sa.String(length=255), nullable=False),
        sa.Column("keywords", sa.JSON(), nullable=False),
        sa.Column("created_for_date", sa.Date(), nullable=False),
        sa.Column("article_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("model_name", sa.String(length=255), nullable=True),
        sa.Column("model_version", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_topics_created_for_date", "topics", ["created_for_date"])

    op.create_table(
        "article_topics",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "article_id",
            sa.Integer(),
            sa.ForeignKey("articles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "topic_id",
            sa.Integer(),
            sa.ForeignKey("topics.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("probability", sa.Float(), nullable=False, server_default="1.0"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "article_id", "topic_id", name="uq_article_topics_article_topic"
        ),
    )
    op.create_index("ix_article_topics_article_id", "article_topics", ["article_id"])
    op.create_index("ix_article_topics_topic_id", "article_topics", ["topic_id"])

    op.create_table(
        "alerts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("kind", sa.String(length=64), nullable=False),
        sa.Column("subject_type", sa.String(length=32), nullable=False),
        sa.Column("subject_id", sa.Integer(), nullable=False),
        sa.Column(
            "detected_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("magnitude", sa.Float(), nullable=False),
        sa.Column("baseline", sa.Float(), nullable=False),
        sa.Column("details_json", sa.JSON(), nullable=True),
        sa.Column("notified_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_alerts_detected_at", "alerts", ["detected_at"])
    op.create_index("ix_alerts_subject", "alerts", ["subject_type", "subject_id"])


def downgrade() -> None:
    op.drop_index("ix_alerts_subject", table_name="alerts")
    op.drop_index("ix_alerts_detected_at", table_name="alerts")
    op.drop_table("alerts")

    op.drop_index("ix_article_topics_topic_id", table_name="article_topics")
    op.drop_index("ix_article_topics_article_id", table_name="article_topics")
    op.drop_table("article_topics")

    op.drop_index("ix_topics_created_for_date", table_name="topics")
    op.drop_table("topics")

    op.drop_table("article_embeddings")
    op.drop_table("article_sentiment")

    op.drop_index("ix_article_entities_entity_id", table_name="article_entities")
    op.drop_index("ix_article_entities_article_id", table_name="article_entities")
    op.drop_table("article_entities")

    op.drop_index("ix_entity_aliases_alias", table_name="entity_aliases")
    op.drop_index("ix_entity_aliases_entity_id", table_name="entity_aliases")
    op.drop_table("entity_aliases")
    op.drop_table("entities")

    if _is_postgresql():
        op.execute("DROP TRIGGER IF EXISTS trg_articles_search_vector ON articles;")
        op.execute("DROP FUNCTION IF EXISTS articles_search_vector_update();")

    op.drop_index("ix_articles_search_vector", table_name="articles")
    op.drop_column("articles", "search_vector")
