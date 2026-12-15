# LaTeX OCR

Upload a crop containing a single math formula, or select one of the six typeset examples. The app returns copyable LaTeX and displays the reference expression for built-in samples. Compare predictions with the image before reuse.

- [RapidLaTeXOCR ONNX model](/models/tungn197/latex-ocr-onnx?tab=files)
- [Labeled formula samples](/datasets/tungn197/latex-ocr-samples?tab=files)

The runtime loads the three ONNX graphs and tokenizer from the model repository and uses ONNX Runtime CUDA in the hosted Space. For a local Docker build, clone the model repository with Git LFS into a separate folder and copy its ONNX files, tokenizer.json, and config.yaml into weights/ before building.

Local Docker builds default to CPU. To run locally with CUDA, build with `--build-arg ONNXRUNTIME_PACKAGE=onnxruntime-gpu[cuda,cudnn]==1.26.0` and start with `--gpus all -e LATEX_OCR_DEVICE=cuda`.
