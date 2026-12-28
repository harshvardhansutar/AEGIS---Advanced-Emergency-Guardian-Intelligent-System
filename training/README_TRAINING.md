# AEGIS Path A — Custom Security Model Training Guide

Train a specialized 5-class YOLOv8 security checkpoint (`gun`, `knife`, `fire`, `smoke`, `bag`) on **Google Colab (free T4 GPU)** in ~20–30 minutes so your laptop CPU runs accurate, real-world CCTV detection without relying solely on generic COCO classes.

---

## Step 1: Open & Run the Colab Notebook
1. Upload [`AEGIS_Custom_YOLOv8_Training.ipynb`](AEGIS_Custom_YOLOv8_Training.ipynb) to [Google Colab](https://colab.research.google.com).
2. Set **Runtime → Change runtime type → T4 GPU**.
3. Create a free [Roboflow](https://app.roboflow.com) account, pick public YOLOv8-format CCTV datasets for:
   - **Weapons** (`gun`, `pistol`, `knife`)
   - **Fire & Smoke** (`fire`, `smoke`)
   - **Abandoned Luggage / Bags** (`bag`, `backpack`, `handbag`, `suitcase`)
4. Paste your Roboflow API key & dataset slugs into Cell 3 and run all cells.

## Step 2: Install Trained Weights into AEGIS
1. Download the exported `aegis_custom.pt` file from Colab.
2. Place it inside your project at:
   ```
   AEGISv1/models/aegis_custom.pt
   ```
3. Restart AEGIS (`.\start_aegis.ps1`). [`SecurityObjectDetector`](../src/object_detector.py) loads `models/aegis_custom.pt` automatically alongside `yolov8n-pose.pt` and `yolov8n.pt`!

## Step 3 (Optional Speed Boost on Intel Windows Laptops)
If live CPU FPS drops when running multiple models, export `yolov8n-pose.pt` to OpenVINO for 2x faster CPU inference:
```powershell
.\venv\Scripts\yolo.exe export model=yolov8n-pose.pt format=openvino
```
Then set `Pose Model Weights` in **Settings** to `yolov8n-pose_openvino_model`.
