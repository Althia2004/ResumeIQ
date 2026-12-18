"""Load the verified Model D export once and record experimental screening results."""
from functools import lru_cache
from hashlib import file_digest
import json
import logging
import os
from pathlib import Path
from threading import Lock

from database.db import get_application, save_screening

MODEL_BUNDLE = Path(__file__).with_name("model_files")
MODEL_ID = "D_combined"
FIT_LABELS = ("Good Fit", "Potential Fit", "No Fit")
# Hashes from the user-supplied export. Verify them before opening pickle-based files.
ARTIFACT_HASHES = {
    "metadata.json": "e2c414f842ae47cf87fc55e147454e8c5371545b8a3689ccda530a7841fd4374",
    "linear_svc.joblib": "a4983d5844591448a2d3dad0ffc64eb3b65c09f0b0e7a66dd7309b480f282069",
    "semantic_scaler.joblib": "d37c260b14336d86916675f90de3311393dec5472f16e5fadeae24c58f3db06f",
    "tfidf_vectorizer.joblib": "d2297a03304862b1cbf4deffc514056bfaefabf8b73bcc4f1b22e6c319fea5ef",
}
MODEL_VERSION = ARTIFACT_HASHES["linear_svc.joblib"]
LOGGER = logging.getLogger(__name__)
SCREEN_LOCK = Lock()


class ScreeningError(Exception):
    """A data, setup, or prediction error safe to show in the HR workspace."""


@lru_cache(maxsize=1)
def load_predictor():
    for name, expected in ARTIFACT_HASHES.items():
        with (MODEL_BUNDLE / name).open("rb") as artifact:
            if file_digest(artifact, "sha256").hexdigest() != expected:
                raise ValueError(f"Model D artifact does not match the verified export: {name}")

    import torch
    from sentence_transformers import SentenceTransformer
    from ml.model_d import ResumeIQPredictor

    metadata = json.loads((MODEL_BUNDLE / "metadata.json").read_text(encoding="utf-8"))
    device = "cuda" if os.environ.get("RESUMEIQ_MODEL_DEVICE") == "cuda" and torch.cuda.is_available() else "cpu"
    encoder = SentenceTransformer(metadata["encoder_id"], revision=metadata["encoder_sha"],
                                  device=device, local_files_only=True)
    predictor = ResumeIQPredictor(MODEL_BUNDLE, encoder=encoder, device=device)
    if (metadata["model"] != MODEL_ID or tuple(predictor.labels) != FIT_LABELS
            or predictor.svc.n_features_in_ != metadata["n_features"]):
        raise ValueError("Model D metadata does not match the fitted classifier.")
    return predictor


def _prediction(resume_text, job_description):
    if not resume_text.strip() or not job_description.strip():
        raise ScreeningError("The resume and job description both need readable text.")
    try:
        predictor = load_predictor()
        from ml.model_d import semantic_clean
    except Exception as error:
        LOGGER.warning("Model D loading failed (%s).", type(error).__name__)
        raise ScreeningError("Model D or its cached encoder could not load. Check the local setup.") from error

    if not semantic_clean(resume_text) or not semantic_clean(job_description):
        raise ScreeningError("The resume or job description is empty after Model D preprocessing.")
    try:
        result = predictor.predict(resume_text, job_description)
        if result["label"] not in FIT_LABELS:
            raise ValueError("Unknown Model D label.")
        return result
    except Exception as error:
        LOGGER.warning("Model D prediction failed (%s).", type(error).__name__)
        raise ScreeningError("Model D could not generate a recommendation. Try running screening again.") from error


def predict_fit(resume_text, job_description):
    return _prediction(resume_text, job_description)["label"]


def _job_text(record):
    if not record["description"].strip():
        raise ScreeningError("The job description is missing.")
    text = f"Job Title: {record['job_title']}\n\n{record['description']}"
    if record["requirements"].strip():
        text += "\n\nRequirements:\n" + record["requirements"]
    return text


def reproduced_scores(record):
    """Recompute current scores without saving or replacing the recorded recommendation."""
    if (record["screening_status"] != "Screened" or record["model_id"] != MODEL_ID
            or record["model_version"] != MODEL_VERSION):
        return None
    try:
        with SCREEN_LOCK:
            result = _prediction(record["resume_text"], _job_text(record))
    except ScreeningError:
        return None
    if result["label"] != record["fit_label"]:
        return None
    return result.get("decision_scores")


def screen_application(application_id):
    with SCREEN_LOCK:
        record = get_application(application_id)
        if record is None:
            raise ValueError("Application not found.")
        try:
            label = predict_fit(record["resume_text"], _job_text(record))
        except ScreeningError as error:
            save_screening(application_id, MODEL_ID, MODEL_VERSION, error_details=str(error))
            return "Screening failed"
        save_screening(application_id, MODEL_ID, MODEL_VERSION, fit_label=label)
        return "Screened"
