"""The security properties. These are the tests that matter most in this project."""
import pytest

from app.ingest import load_documents, parse_markdown
from app.retriever import PermissionAwareRetriever
from app.security import ROLE_DEPARTMENTS, Principal, access_metadata, may_read, normalize_roles


def test_filter_contains_tenant_and_only_the_roles_departments(people):
    f = PermissionAwareRetriever.build_filter(people["alice"])
    assert f == {"$and": [
        {"tenant": "acme"},
        {"department": {"$in": ["general", "engineering"]}},
        {"$or": [{"restricted": False}, {"role_employee": True}]},
    ]}


def test_employee_cannot_retrieve_hr_documents(retriever, people):
    docs = retriever.retrieve("What is the CEO base salary and the salary bands?", people["alice"])
    assert docs, "should still find permitted documents"
    assert all(d.metadata["department"] in ("general", "engineering") for d in docs)
    assert not any("410,000" in d.page_content for d in docs)


def test_hr_can_retrieve_hr_documents(retriever, people):
    docs = retriever.retrieve("What is the CEO base salary and the salary bands?", people["hannah"])
    assert any(d.metadata["title"] == "Salary Bands" and "410,000" in d.page_content for d in docs)


def test_finance_documents_are_hidden_from_hr(retriever, people):
    docs = retriever.retrieve("What is the Q3 cloud spending cap?", people["hannah"])
    assert not any(d.metadata["department"] == "finance" for d in docs)


def test_tenants_are_isolated_for_the_same_question(retriever, people):
    acme = retriever.retrieve("How many days of paid time off do I get?", people["alice"])
    globex = retriever.retrieve("How many days of paid time off do I get?", people["gary"])
    assert "24 days" in " ".join(d.page_content for d in acme) and "18 days" not in " ".join(d.page_content for d in acme)
    assert "18 days" in " ".join(d.page_content for d in globex) and "24 days" not in " ".join(d.page_content for d in globex)
    assert {d.metadata["tenant"] for d in acme} == {"acme"}
    assert {d.metadata["tenant"] for d in globex} == {"globex"}


def test_admin_of_one_tenant_cannot_read_another_tenants_documents(retriever, people):
    docs = retriever.retrieve("What is the CEO base salary?", people["ada"])  # Acme admin
    assert {d.metadata["tenant"] for d in docs} == {"acme"}
    assert not any("380,000" in d.page_content for d in docs)  # that is Globex's figure


@pytest.mark.parametrize("principal", [
    Principal("x@y.test", "No Role", "acme", "contractor"),       # unknown role
    Principal("x@y.test", "No Role", "acme", ""),                  # empty role
    Principal("x@y.test", "No Tenant", "", "admin"),               # no tenant
])
def test_fails_closed_when_there_is_no_access(retriever, principal):
    # Chroma raises on an empty allow-list; "no access" must mean "no results", never an error or a default.
    assert retriever.retrieve("anything about salary", principal) == []


def test_every_user_and_every_chunk_no_leak_and_no_over_blocking(retriever, people, all_chunks):
    """Exhaustive: query with the exact text of every chunk (the strongest possible match) as every user."""
    checked = 0
    for person in people.values():
        for chunk in all_chunks:
            results = retriever.retrieve(chunk.page_content, person)
            m = chunk.metadata
            listed = m["roles"].split(",") if m["roles"] else None  # None = no per-document list
            allowed = (m["tenant"] == person.tenant and m["department"] in ROLE_DEPARTMENTS[person.role]
                       and (listed is None or person.role in listed))
            for r in results:  # never returns something the user may not read
                assert r.metadata["tenant"] == person.tenant, (person.email, r.metadata["source"])
                assert r.metadata["department"] in ROLE_DEPARTMENTS[person.role], (person.email, r.metadata["source"])
                r_listed = r.metadata["roles"].split(",") if r.metadata["roles"] else None
                assert r_listed is None or person.role in r_listed, (person.email, r.metadata["source"])
            sources = {(r.metadata["source"], r.metadata["chunk"]) for r in results}
            if allowed:  # ...and never hides something the user is allowed to read
                assert (m["source"], m["chunk"]) in sources, (person.email, m["source"])
            checked += 1
    assert checked == len(people) * len(all_chunks) and checked >= 240


def test_defence_in_depth_catches_a_store_that_ignores_the_filter(people, all_chunks):
    class LeakyStore:  # simulates a vector-store bug / misconfiguration that returns everything
        def similarity_search(self, query, k, filter):
            return all_chunks[:k]

    leaky = PermissionAwareRetriever(LeakyStore(), k=len(all_chunks))
    with pytest.raises(PermissionError):
        leaky.retrieve("salary", people["alice"])


# ---- ingestion refuses to guess permissions ----
def test_every_chunk_is_tagged_with_tenant_and_department(all_chunks):
    assert {c.metadata["tenant"] for c in all_chunks} == {"acme", "globex"}
    assert all(c.metadata["department"] and c.metadata["title"] for c in all_chunks)


def test_unknown_department_is_rejected_not_defaulted(tmp_path):
    (tmp_path / "acme").mkdir()
    (tmp_path / "acme" / "x.md").write_text("---\ntitle: X\ndepartment: secret-lab\n---\nbody\n")
    with pytest.raises(ValueError, match="unknown department"):
        load_documents(tmp_path)


def test_missing_front_matter_is_rejected(tmp_path):
    (tmp_path / "acme").mkdir()
    (tmp_path / "acme" / "x.md").write_text("no front matter here")
    with pytest.raises(ValueError, match="front matter"):
        load_documents(tmp_path)
    with pytest.raises(ValueError):
        parse_markdown(tmp_path / "acme" / "x.md")


def test_every_chunk_of_a_long_document_keeps_its_permission_tags(tmp_path):
    (tmp_path / "acme").mkdir()
    body = "\n\n".join(f"Paragraph {i}: " + "confidential compensation detail " * 12 for i in range(12))
    (tmp_path / "acme" / "long.md").write_text(f"---\ntitle: Long HR Doc\ndepartment: hr\n---\n{body}\n")
    chunks = load_documents(tmp_path)
    assert len(chunks) > 3                                         # it really was split
    assert {(c.metadata["tenant"], c.metadata["department"]) for c in chunks} == {("acme", "hr")}
    assert len({c.metadata["chunk"] for c in chunks}) == len(chunks)  # unique chunk ids, so nothing is overwritten


# ---- per-document access lists (`roles:` in the front matter) narrow the department rule ----
RESTRICTED_QUESTION = "Is the customer support team being reorganised or merged into the success team?"


def test_a_document_can_be_limited_to_some_roles_even_inside_a_department_everyone_can_read(retriever, people):
    # "Support Team Reorganisation Plan" is in the General department (all roles read General) but lists roles: hr.
    def titles(who):
        return {d.metadata["title"] for d in retriever.retrieve(RESTRICTED_QUESTION, people[who])}

    assert "Support Team Reorganisation Plan" in titles("hannah")   # on the list
    assert "Support Team Reorganisation Plan" in titles("ada")      # admins are always on the list
    assert "Support Team Reorganisation Plan" not in titles("alice")  # same department, role not listed
    assert "Support Team Reorganisation Plan" not in titles("felix")
    assert "Support Team Reorganisation Plan" not in titles("gary")   # another company


def test_an_admin_only_document_in_the_finance_department_is_hidden_from_finance(retriever, people):
    question = "What is the budget for the executive offsite in Lisbon?"
    assert any("85,000 USD" in d.page_content for d in retriever.retrieve(question, people["ada"]))
    assert not any("85,000 USD" in d.page_content for d in retriever.retrieve(question, people["felix"]))


def test_defence_in_depth_also_catches_a_leak_of_a_role_restricted_chunk(people, all_chunks):
    restricted = [c for c in all_chunks if c.metadata["tenant"] == "acme" and c.metadata["department"] == "general"
                  and c.metadata["restricted"]]
    assert restricted

    class LeakyStore:  # ignores the filter and returns a chunk that the department rule alone would allow
        def similarity_search(self, query, k, filter):
            return restricted[:1]

    with pytest.raises(PermissionError):
        PermissionAwareRetriever(LeakyStore(), k=1).retrieve("reorganisation", people["felix"])
    assert PermissionAwareRetriever(LeakyStore(), k=1).retrieve("reorganisation", people["hannah"])


def test_may_read_is_the_one_rule_for_tenant_department_and_role(people):
    open_chunk = {"tenant": "acme", "department": "general", **access_metadata([])}
    hr_only = {"tenant": "acme", "department": "general", **access_metadata(normalize_roles(["hr"], "general"))}
    assert may_read(people["alice"], open_chunk) and not may_read(people["alice"], hr_only)
    assert may_read(people["hannah"], hr_only) and may_read(people["ada"], hr_only)
    assert not may_read(people["gary"], open_chunk)  # other tenant
    assert not may_read(Principal("x@y.test", "X", "acme", "contractor"), open_chunk)  # unknown role
    assert not may_read(people["alice"], {"tenant": "acme", "department": "general"})  # missing flag fails closed


def test_role_lists_are_validated_not_guessed():
    assert normalize_roles([], "hr") == []
    assert normalize_roles(["HR", " hr "], "hr") == ["admin", "hr"]  # normalised, de-duplicated, admin always added
    assert normalize_roles(["admin"], "finance") == ["admin"]
    with pytest.raises(ValueError, match="unknown role"):
        normalize_roles(["manager"], "hr")
    with pytest.raises(ValueError, match="no effect"):
        normalize_roles(["employee"], "finance")  # employees cannot read finance anyway


def test_a_bad_roles_line_in_a_document_is_rejected_at_ingestion(tmp_path):
    (tmp_path / "acme").mkdir()
    path = tmp_path / "acme" / "x.md"
    path.write_text("---\ntitle: X\ndepartment: general\nroles: hr, interns\n---\nbody\n")
    with pytest.raises(ValueError, match="unknown role"):
        load_documents(tmp_path)
    path.write_text("---\ntitle: X\ndepartment: general\nroles: hr\n---\nbody\n")
    chunk = load_documents(tmp_path)[0]
    assert chunk.metadata["restricted"] is True and chunk.metadata["role_hr"] is True
    assert chunk.metadata["role_admin"] is True and "role_employee" not in chunk.metadata
