# YOLO Object Detection

Open the **App** tab to upload a JPEG, PNG, or WebP image or try the street sample. Adjust the minimum confidence and select **Detect objects** to see bounding boxes, class labels, and scores.

The Space runs [`yolo12n.onnx`](/local-spaces/tungn197/yolo-object-detection/model/yolo12n.onnx). This file is also available in the Space's **Files** tab. It was exported with NMS from the COCO-pretrained [Ultralytics YOLO12n checkpoint](https://github.com/ultralytics/assets/releases/download/v8.4.0/yolo12n.pt). It runs on CPU with ONNX Runtime. Coordinates are in original image pixels. The Flask service processes the image in memory.

## Run locally

```bash
git lfs pull
docker build -t yolo-object-detection .
docker run --rm -p 127.0.0.1:8080:8080 yolo-object-detection
```

Open http://127.0.0.1:8080. The CSGHub deployment sets `CSGHUB_SPACE_ACCESS_URL` to verify the signed-in user's Space access before accepting requests.

Model and sample credits go to [YOLO12 and Ultralytics](https://docs.ultralytics.com/models/yolo12/) and the [Ultralytics bus sample](https://github.com/ultralytics/ultralytics/blob/main/ultralytics/assets/bus.jpg). The Space and bundled model are provided under AGPL-3.0.
