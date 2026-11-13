"""Run the complete vision path on one fixed image, without ROS or motion."""

import argparse
from contextlib import nullcontext
from dataclasses import asdict
import json
from typing import Sequence, cast

import cv2

from .images import FileImageStore
from .preprocess import Image
from .vision import VisionScanner
from .vision_config import VisionConfig
from .vision_devices import FixedPredictions, OmModel


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    models = parser.add_mutually_exclusive_group(required=True)
    models.add_argument("--model")
    models.add_argument("--predictions")
    parser.add_argument("--input", required=True)
    parser.add_argument("--image-root", required=True)
    parser.add_argument("--batch-id", required=True)
    parser.add_argument("--scan-id", required=True)
    parser.add_argument("--device-id", type=int, default=0)
    args = parser.parse_args(argv)
    try:
        config = VisionConfig.load(args.config)
        model = (OmModel(args.model, config.model_size, args.device_id) if args.model
                 else FixedPredictions(args.predictions))
    except (ValueError, OSError) as error:
        parser.error(str(error))

    def capture() -> Image:
        image = cv2.imread(args.input, cv2.IMREAD_COLOR)
        if image is None:
            raise OSError("input image could not be decoded")
        return cast(Image, image)

    with model if isinstance(model, OmModel) else nullcontext(model):
        result = VisionScanner(capture, model, FileImageStore(args.image_root), config=config,
                               model_version=model.model_version).scan(args.batch_id, args.scan_id)
        print(json.dumps(asdict(result), ensure_ascii=False, allow_nan=False))
    raise SystemExit(0 if result.status == "OK" else 2)


if __name__ == "__main__":
    main()
