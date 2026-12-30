# pip install huggingface_hub
from huggingface_hub import hf_hub_download
from ultralytics import YOLO
from config import (
    MODELS_DIR
)

model = YOLO(hf_hub_download("dronefreak/visdrone-yolo11x", "best.pt"))
model.save(MODELS_DIR / "yolo11x-visdrone.pt")