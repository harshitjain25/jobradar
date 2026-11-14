"""Turn a job into a 384-number vector so similar jobs (and later, a resume) land close together.

Uses BAAI/bge-small-en-v1.5 through fastembed (ONNX, runs on CPU, free, no API key).
The model (~130 MB) downloads from Hugging Face on first use and is cached locally.
"""

from .schema import JobExtraction

MODEL_NAME = "BAAI/bge-small-en-v1.5"
DIMENSIONS = 384


def embedding_text(title: str, company: str, ex: JobExtraction) -> str:
    """A compact, information-dense description; bge-small reads at most 512 tokens."""
    skills = ", ".join(ex.required_skills + ex.preferred_skills)
    return (
        f"{title} at {company}. {ex.summary} "
        f"Role: {ex.role_family.replace('_', ' ')}, {ex.seniority.replace('_', ' ')}. "
        f"Skills: {skills}."
    )


class Embedder:
    def __init__(self, model_name: str = MODEL_NAME):
        from fastembed import TextEmbedding  # imported lazily: slow import, not needed in tests

        self.model = TextEmbedding(model_name=model_name)

    def embed(self, texts: list[str]) -> list:
        return list(self.model.embed(texts))  # numpy arrays; pgvector adapts them directly
