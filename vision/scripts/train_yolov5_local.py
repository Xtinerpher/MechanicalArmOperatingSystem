"""Train the locally prepared course YOLOv5 v7.0 copy without GUI configuration."""

from pathlib import Path
import argparse
import csv
import os
import shutil
import sys


def save_epoch_plot(results_file: Path, charts_dir: Path, epoch: int) -> Path | None:
    with results_file.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream, skipinitialspace=True)
        reader.fieldnames = [name.strip() for name in reader.fieldnames or []]
        rows = list(reader)
    if not rows:
        return None
    import matplotlib.pyplot as plt

    epochs = [int(float(row["epoch"])) + 1 for row in rows]
    groups = [
        ("Loss", ("train/box_loss", "train/obj_loss", "train/cls_loss",
                  "val/box_loss", "val/obj_loss", "val/cls_loss")),
        ("Detection metrics", ("metrics/precision", "metrics/recall",
                                "metrics/mAP_0.5", "metrics/mAP_0.5:0.95")),
    ]
    figure, axes = plt.subplots(2, 1, figsize=(10, 8), constrained_layout=True)
    for axis, (title, columns) in zip(axes, groups):
        for column in columns:
            axis.plot(epochs, [float(row[column]) for row in rows], label=column)
        axis.set_title(title)
        axis.set_xlabel("Epoch")
        axis.grid(alpha=0.25)
        axis.legend(fontsize=8, ncol=3)
    figure.suptitle(f"Training through epoch {epoch + 1}")
    charts_dir.mkdir(parents=True, exist_ok=True)
    path = charts_dir / f"epoch{epoch + 1:04d}.png"
    figure.savefig(path, dpi=130)
    plt.close(figure)
    return path


def main():
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--epochs", type=int, default=100)
    parser.add_argument("--name", default="third140_topface")
    parser.add_argument("--weights", type=Path)
    parser.add_argument("--data-dir", type=Path, default=Path("datasets/first140_topface"))
    args = parser.parse_args()
    if args.epochs < 1 or Path(args.name).name != args.name:
        parser.error("Use positive epochs and a single directory name")
    code = root / ".tools/model-adapter/yolov5_v7_gpu"
    data = args.data_dir if args.data_dir.is_absolute() else root / args.data_dir
    weights = args.weights or root / "vision/models/yolov5s.pt"
    weights = weights.resolve()
    output = root / "vision/runs" / args.name
    for file in (code / "train.py", data / "data.yaml", data / "hyp.yaml", weights):
        if not file.is_file():
            raise FileNotFoundError(file)
    if output.exists():
        raise FileExistsError(f"Choose a new run name: {output}")
    checkpoint_budget = max(weights.stat().st_size * 6, 128 * 1024 * 1024) * args.epochs
    free_bytes = shutil.disk_usage(output.parent).free
    if free_bytes < checkpoint_budget + 2 * 1024**3:
        raise OSError(f"Need about {checkpoint_budget / 1024**3:.1f} GiB for checkpoints plus 2 GiB working space; only {free_bytes / 1024**3:.1f} GiB is free")

    cache = root / ".environment-setup/first-training-20261023/font-cache"
    cache.mkdir(parents=True, exist_ok=True)
    os.environ["YOLOV5_CONFIG_DIR"] = str(cache)
    os.environ["YOLOv5_AUTOINSTALL"] = "false"
    os.environ["WANDB_MODE"] = "disabled"
    os.environ["COMET_MODE"] = "DISABLED"
    os.environ["CUBLAS_WORKSPACE_CONFIG"] = ":4096:8"
    os.chdir(code)
    sys.path.insert(0, str(code))
    import torch
    import train
    from utils.callbacks import Callbacks
    from utils.torch_utils import select_device

    if not torch.cuda.is_available():
        raise RuntimeError("This entry point requires the verified CUDA environment")
    sys.argv = [str(code / "train.py")]
    opt = train.parse_opt()
    opt.data = str(data / "data.yaml")
    opt.hyp = str(data / "hyp.yaml")
    opt.weights = str(weights)
    opt.save_dir = str(output)
    opt.epochs = args.epochs
    opt.batch_size = 4
    opt.imgsz = 640
    opt.workers = 0
    opt.device = "0"
    opt.noplots = False
    opt.seed = 42
    opt.early_stopping = False
    opt.early_stopping_tolerance = 10
    opt.early_stopping_threshold = 0.99
    opt.save_period = 1

    def save_epoch_artifacts(last, epoch, final_epoch, best_fitness, fitness):
        save_epoch_plot(output / "results.csv", output / "epoch_plots", epoch)

    callbacks = Callbacks()
    callbacks.register_action("on_model_save", name="save_epoch_plot", callback=save_epoch_artifacts)
    print(f"Saving one checkpoint and one cumulative result plot per epoch; estimated checkpoint budget: {checkpoint_budget / 1024**3:.1f} GiB", flush=True)
    print(f"GPU: {torch.cuda.get_device_name(0)}; torch: {torch.__version__}", flush=True)
    # Call the training core, leaving the course GUI and its configuration untouched.
    train.train(opt.hyp, opt, select_device("0", batch_size=4), callbacks)


if __name__ == "__main__":
    main()
