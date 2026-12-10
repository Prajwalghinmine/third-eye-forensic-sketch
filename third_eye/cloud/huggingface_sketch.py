"""Text-to-sketch generation through the Hugging Face Inference API.

An eyewitness description (structured fields + free text) is turned into a
carefully worded prompt and sent to a text-to-image model hosted by Hugging
Face (`InferenceClient.text_to_image`). The result is post-processed into a
greyscale pencil-sketch look so it can be compared with the records like any
other sketch.

The model is configurable with HF_MODEL (default FLUX.1-schnell, a fast
open-weight model available on the free Inference API tier).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from huggingface_hub import InferenceClient
from PIL import Image, ImageEnhance, ImageOps

from third_eye.config import get_settings
from third_eye.logging_setup import get_logger

log = get_logger("cloud.hf")

STYLE = ("forensic police composite sketch, front-facing head and shoulders portrait, "
         "graphite pencil drawing on white paper, neutral expression, detailed shading, "
         "monochrome, no colour, centred face, plain background")
NEGATIVE = "colour, photograph, cartoon, anime, 3d render, text, watermark, signature, multiple people, side view"


class SketchGenerationError(RuntimeError):
    """Generation failed; message is safe to show."""


@dataclass
class SuspectDescription:
    gender: str = ""
    age_range: str = ""
    complexion: str = ""
    face_shape: str = ""
    hair: str = ""
    eyes: str = ""
    eyebrows: str = ""
    nose: str = ""
    lips: str = ""
    facial_hair: str = ""
    marks: str = ""
    extra: str = ""
    accessories: list[str] = field(default_factory=list)

    def to_prompt(self) -> str:
        """Compose the final prompt: subject first, then features, then style."""
        subject = " ".join(p for p in (self.age_range, self.complexion, self.gender or "person") if p)
        features = [
            f"{self.face_shape} face" if self.face_shape else "",
            f"{self.hair} hair" if self.hair else "",
            f"{self.eyes} eyes" if self.eyes else "",
            f"{self.eyebrows} eyebrows" if self.eyebrows else "",
            f"{self.nose} nose" if self.nose else "",
            f"{self.lips} lips" if self.lips else "",
            self.facial_hair,
            self.marks,
            ", ".join(self.accessories),
            self.extra,
        ]
        details = ", ".join(f.strip() for f in features if f and f.strip())
        return f"{STYLE}. Subject: {subject}" + (f", {details}" if details else "") + "."


def to_pencil_sketch(image: Image.Image) -> Image.Image:
    """Normalise any generated image to a clean greyscale sketch."""
    gray = ImageOps.grayscale(image)
    gray = ImageOps.autocontrast(gray, cutoff=1)
    gray = ImageEnhance.Contrast(gray).enhance(1.15)
    return gray.convert("RGB")


def generate_sketch(description: SuspectDescription, model: str | None = None,
                    seed: int | None = None, client: InferenceClient | None = None) -> tuple[Image.Image, str]:
    """Generate a sketch. Returns (image, prompt_used)."""
    settings = get_settings()
    if client is None:
        if not settings.hf_configured:
            raise SketchGenerationError("Hugging Face token is not configured (HF_API_KEY in .env).")
        client = InferenceClient(token=settings.hf_token, timeout=120)
    model_id = model or settings.hf_model
    prompt = description.to_prompt()
    kwargs: dict = {"model": model_id, "width": 768, "height": 1024}
    if "flux" not in model_id.lower():  # FLUX models do not accept negative prompts
        kwargs["negative_prompt"] = NEGATIVE
    if seed is not None:
        kwargs["seed"] = seed
    log.info("Requesting HF sketch from %s", model_id)
    try:
        image = client.text_to_image(prompt, **kwargs)
    except Exception as exc:  # huggingface_hub raises HTTP and provider-specific errors
        text = str(exc)
        if "401" in text or "403" in text:
            hint = "The Hugging Face token was rejected or lacks inference permission."
        elif "402" in text:
            hint = ("Your Hugging Face account has no Inference Provider credits left. "
                    "Add pre-paid credits or a PRO plan at huggingface.co/settings/billing, then try again.")
        elif "410" in text or "404" in text:
            hint = f"Model '{model_id}' is not available on the Inference API. Try black-forest-labs/FLUX.1-schnell."
        elif "429" in text:
            hint = "Hugging Face rate limit reached. Wait a minute and try again."
        elif "503" in text:
            hint = "The model is loading on Hugging Face. Try again in about 30 seconds."
        else:
            hint = text[:300]
        log.error("HF generation failed: %s", text[:500])
        raise SketchGenerationError(hint) from exc
    return to_pencil_sketch(image), prompt
