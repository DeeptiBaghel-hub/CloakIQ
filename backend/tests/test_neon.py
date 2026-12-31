from dataclasses import replace

import pytest

from app.db import Database
from app.embeddings import HashingEmbeddings
from app.ingest import ingest, open_store
from app.neon import NeonVectorStore
from app.retriever import PermissionAwareRetriever


def test_neon_acl_query_is_tenant_and_department_scoped(people):
    principal = people["alice"]

    clause, params = NeonVectorStore._acl_filter(PermissionAwareRetriever.build_filter(principal))

    assert clause == (
        "metadata->>'tenant' = %s AND metadata->>'department' = ANY(%s) "
        "AND (metadata->>'restricted' = 'false' OR metadata->>%s = 'true')"
    )
    assert params == [principal.tenant, list(principal.departments), "role_employee"]


@pytest.mark.parametrize("where", [
    None,
    {},
    {"$and": [{"tenant": "acme"}]},
    {"$and": [{"tenant": "acme"}, {"department": {"$in": []}}]},
    {"$and": [{"tenant": "acme"}, {"department": {"$in": ["engineering"], "not": "allowed"}}]},
    # the per-document role clause is mandatory: a caller that forgets it must get nothing, not restricted documents
    {"$and": [{"tenant": "acme"}, {"department": {"$in": ["engineering"]}}]},
    # ...and only the exact shape is accepted
    {"$and": [{"tenant": "acme"}, {"department": {"$in": ["engineering"]}},
              {"$or": [{"restricted": True}, {"role_employee": True}]}]},
    {"$and": [{"tenant": "acme"}, {"department": {"$in": ["engineering"]}},
              {"$or": [{"restricted": False}, {"role_employee": False}]}]},
    {"$and": [{"tenant": "acme"}, {"department": {"$in": ["engineering"]}},
              {"$or": [{"restricted": False}, {"x'; DROP TABLE users; --": True}]}]},
    {"$and": [{"tenant": "acme"}, {"department": {"$in": ["engineering"]}},
              {"$or": [{"restricted": False}, {"role_employee": True, "role_admin": True}]}]},
])
def test_neon_acl_filter_fails_closed_for_invalid_or_empty_filters(where):
    assert NeonVectorStore._acl_filter(where) == ("FALSE", [])


def test_neon_retrieval_sends_acl_predicates_to_postgres(monkeypatch, people):
    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def execute(self, query, params):
            self.query = query
            self.params = params
            return self

        def fetchall(self):
            return [{
                "content": "Acme engineering content",
                "metadata": {"tenant": "acme", "department": "engineering"},
            }]

    connection = FakeConnection()
    monkeypatch.setattr("app.neon.psycopg.connect", lambda *args, **kwargs: connection)
    store = NeonVectorStore.__new__(NeonVectorStore)
    store.database_url = "postgresql://test"
    store.collection_name = "clearance_hashing"
    store.table = "document_chunks_1024"
    store.embeddings = HashingEmbeddings()
    store.dimensions = 1024
    principal = people["alice"]
    where = PermissionAwareRetriever.build_filter(principal)

    results = store.similarity_search("engineering", filter=where)

    assert len(results) == 1
    assert "metadata->>'tenant' = %s" in connection.query
    assert "metadata->>'department' = ANY(%s)" in connection.query
    assert "metadata->>'restricted' = 'false' OR metadata->>%s = 'true'" in connection.query
    assert connection.params[:4] == ["clearance_hashing", "acme", ["general", "engineering"], "role_employee"]


def test_neon_vector_literal_checks_dimensions_and_finite_values():
    assert NeonVectorStore._vector_literal([0.25, -0.5], 2) == "[0.25,-0.5]"
    with pytest.raises(ValueError, match="exactly 2 finite values"):
        NeonVectorStore._vector_literal([0.1], 2)
    with pytest.raises(ValueError, match="exactly 2 finite values"):
        NeonVectorStore._vector_literal([float("nan"), 1.0], 2)


def test_sqlite_document_registry_is_tenant_scoped_and_deletable(tmp_path):
    database = Database(tmp_path / "documents.db")
    database.create_document("doc-1", "acme", "Benefits", "hr", "Benefits content")
    database.create_document("doc-2", "globex", "Benefits", "hr", "Other company's content")

    assert [row["id"] for row in database.list_documents("acme")] == ["doc-1"]
    assert {row["id"] for row in database.list_all_documents()} == {"doc-1", "doc-2"}
    assert not database.delete_document("doc-1", "globex")
    assert database.delete_document("doc-1", "acme")
    assert database.list_documents("acme") == []


def test_ingest_restores_uploaded_chunks_from_persistent_document_rows(settings, tmp_path):
    settings = replace(settings, data_dir=tmp_path / "empty-data", db_path=tmp_path / "db" / "app.db",
                       chroma_dir=tmp_path / "chroma")
    uploaded = [{
        "id": "persisted-doc",
        "tenant": "acme",
        "title": "Remote policy",
        "department": "general",
        "content": "The office closes at six on Fridays.",
    }]
    store = open_store(settings, HashingEmbeddings())

    _, first_count = ingest(settings, store, persisted_documents=uploaded)
    _, second_count = ingest(settings, store, persisted_documents=uploaded)
    results = store.similarity_search(
        "What time does the office close?",
        filter={
            "$and": [
                {"tenant": "acme"},
                {"department": {"$in": ["general"]}},
            ]
        },
    )

    assert first_count == 1
    assert second_count == 0
    assert results[0].metadata["source"] == "acme/uploads/persisted-doc.md"


def test_ingest_replaces_changed_chunks_and_removes_deleted_sources(settings, tmp_path):
    data_dir = tmp_path / "data"
    tenant_dir = data_dir / "acme"
    tenant_dir.mkdir(parents=True)
    document = tenant_dir / "policy.md"
    document.write_text(
        "---\ntitle: Policy\ndepartment: general\n---\n\nThe old policy is valid.",
        encoding="utf-8",
    )
    settings = replace(
        settings,
        data_dir=data_dir,
        db_path=tmp_path / "db" / "app.db",
        chroma_dir=tmp_path / "chroma",
    )
    store = open_store(settings, HashingEmbeddings())

    _, first_count = ingest(settings, store)
    document.write_text(
        "---\ntitle: Policy\ndepartment: general\n---\n\nThe revised policy is valid.",
        encoding="utf-8",
    )
    _, changed_count = ingest(settings, store)
    changed = store.get(include=["documents", "metadatas"])

    assert first_count == 1
    assert changed_count == 1
    assert changed["documents"] == ["The revised policy is valid."]
    assert changed["metadatas"][0]["source"] == "acme/policy.md"

    document.unlink()
    _, deleted_count = ingest(settings, store)

    assert deleted_count == 0
    assert store.get()["ids"] == []


def test_an_existing_sqlite_database_gains_the_roles_column_without_losing_documents(tmp_path):
    import sqlite3

    path = tmp_path / "old.db"
    with sqlite3.connect(path) as conn:  # the schema as it was before per-document roles existed
        conn.execute("CREATE TABLE documents (id TEXT PRIMARY KEY, tenant TEXT NOT NULL, title TEXT NOT NULL, "
                     "department TEXT NOT NULL, content TEXT NOT NULL)")
        conn.execute("INSERT INTO documents VALUES ('old', 'acme', 'Old doc', 'hr', 'content')")
    database = Database(path)
    assert database.list_documents("acme")[0]["roles"] == ""
    database.create_document("new", "acme", "New doc", "hr", "content", "admin,hr")
    assert {d["id"]: d["roles"] for d in database.list_documents("acme")} == {"old": "", "new": "admin,hr"}
