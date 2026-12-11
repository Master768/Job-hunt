"""Step 1: JD parser returning structured ParsedJD via LLM."""

from jobpilot.llm.client import LLMClient
from jobpilot.schemas import ParsedJD

JD_PARSER_SYSTEM_PROMPT = """You are an expert technical recruiter and job description parser.
Extract structured requirements from the provided job description.
Rules:
- Put explicitly required items ("required", "must have", "strong knowledge of") in must_have_skills.
- Put softer or bonus items ("basic understanding", "a plus", "preferred", "nice to have", "familiarity with") in nice_to_have_skills.
- Keep each skill concise (e.g., "Python", "Kubernetes", "RAG", "PostgreSQL").
- Summarize key responsibilities as clear, atomic statements.
- Extract important domain/technical keywords.
- Infer seniority as one of: intern, junior, mid, senior, staff, principal, manager, unknown."""


def parse_jd(jd_text: str, llm: LLMClient) -> ParsedJD:
    """Parse raw job description text into a structured ParsedJD model."""
    return llm.complete_structured(
        system_prompt=JD_PARSER_SYSTEM_PROMPT,
        user_prompt=f"Job Description:\n\n{jd_text}",
        response_model=ParsedJD,
    )
