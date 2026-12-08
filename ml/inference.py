"""Production integration point for the *real* exported Model D.

Never substitute keyword matching or random labels for the trained model.
"""
from pathlib import Path

MODEL_BUNDLE = Path(__file__).parent / 'model_files'


def model_status():
    return ('Not connected — export and verify the trained Model D in Colab first. '
            'All applications are stored with AI status "Not screened".')
