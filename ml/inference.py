"""Production integration point for the *real* exported Model D.

Never substitute keyword matching or random labels for the trained model.
"""
from pathlib import Path

MODEL_BUNDLE = Path(__file__).parent / 'model_files'
FIT_LABELS = ('Good Fit', 'Potential Fit', 'No Fit')


def model_status():
    return ('Connect the verified Model D export to generate screening recommendations. '
            'Human review is available now.')


def predict_fit(resume_text: str, job_description: str) -> str | None:
    """Return a Model D fit label when verified inference is wired in."""
    return None
