import threading

import numpy as np

from rapidocr import RapidOCR
from src.utils.log import get_logger
from src.utils.ocr.engines.ocr_engine import OcrEngine

logger = get_logger("rapidocr")


class RapidOcrEngine(OcrEngine):
    """RapidOCR backend."""

    _engine_lock = threading.Lock()

    def __init__(self):
        self._engine = RapidOCR(
            config_path="./rapidocr/config.yaml",
            # params={
            #     "Global.use_det": False,
            #     "Global.use_cls": True,
            #     # "Rec.lang_type": LangRec.EN,
            # },
        )

    def extract(self, image: np.ndarray) -> list[str]:
        """Extracts text from an image using RapidOCR. Returns empty list if failed."""

        try:
            with self._engine_lock:
                result = self._engine(image)

            if not result or not result.txts:
                return []
            return result.txts

        except Exception:
            logger.exception("RapidOCR failed")
            return []
