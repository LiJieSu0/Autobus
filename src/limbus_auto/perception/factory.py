from __future__ import annotations

from pathlib import Path

from limbus_auto.imaging.ocr import OcrEngine
from limbus_auto.imaging.templates import TemplateLibrary, TemplateMatcher
from limbus_auto.perception.scenes import SceneRecognizer, load_scene_defs

PROJECT_ROOT = Path(__file__).resolve().parents[3]
TEMPLATES_DIR = PROJECT_ROOT / "resources" / "templates"
SCENES_TOML = PROJECT_ROOT / "resources" / "ui_layouts" / "scenes.toml"


def build_recognizer(language: str = "en", with_ocr: bool = True) -> SceneRecognizer:
    library = TemplateLibrary(TEMPLATES_DIR, language)
    return SceneRecognizer(
        TemplateMatcher(library),
        load_scene_defs(SCENES_TOML),
        OcrEngine() if with_ocr else None,
    )
