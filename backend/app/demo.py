"""Deterministic demo LLM for public deployments without an API key."""
from __future__ import annotations

import re

from langchain_core.documents import Document

from .chains import Chains, DocGrades, RewrittenQuery, RouteDecision, Verification
from .embeddings import _STOPWORDS


def _words(text: str) -> set[str]:
    return {
        word.rstrip("s")
        for word in re.findall(r"[a-z0-9]+", text.lower())
        if word not in _STOPWORDS and len(word) > 1
    }


_GREETING = re.compile(r"^\s*(hi|hello|hey|thanks|thank you)\b", re.IGNORECASE)


def build_demo_chains() -> Chains:
    def route(question: str) -> RouteDecision:
        # Whole words only: "Hiring process" or "History of ..." are real questions, not greetings.
        return RouteDecision(route="direct" if _GREETING.match(question) else "retrieve")

    def grade(question: str, documents: list[Document]) -> DocGrades:
        question_words = _words(question)
        return DocGrades(
            relevant=[
                index
                for index, document in enumerate(documents, 1)
                if len(question_words & _words(document.page_content)) >= 2
            ]
        )

    def rewrite(question: str, previous: str) -> RewrittenQuery:
        return RewrittenQuery(query=f"{question} company policy")

    def generate(question: str, documents: list[Document], feedback: str | None) -> str:
        question_words = _words(question)
        body = re.sub(r"^#.*$", "", documents[0].page_content, flags=re.M)
        sentences = [
            sentence.strip()
            for sentence in re.split(r"(?<=[.!?])\s+", body.replace("\n", " "))
            if sentence.strip()
        ]
        best = max(
            sentences,
            key=lambda sentence: (
                len(question_words & _words(sentence)),
                bool(re.search(r"\d", sentence)),
            ),
        )
        return f"{best} [1]"

    def verify(question: str, answer: str, documents: list[Document]) -> Verification:
        return Verification(grounded=True)

    def direct(question: str) -> str:
        return "Hello! Ask me about your company's documents."

    return Chains(
        route=route,
        grade=grade,
        rewrite=rewrite,
        generate=generate,
        verify=verify,
        direct=direct,
    )
