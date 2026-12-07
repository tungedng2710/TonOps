#!/usr/bin/env python3
"""Convert PDF and image documents into Markdown with a small VLM in ClearML."""

import argparse
from pathlib import Path
from shutil import copyfile


MODEL_ID = "ibm-granite/granite-docling-258M"
MODEL_REVISION = "982fe3b40f2fa73c365bdb1bcacf6c81b7184bfe"
OUTPUT_ARTIFACTS = {"documents_markdown": "documents.md", "pages_jsonl": "pages.jsonl"}


# ClearML packages each step as a standalone script, so step imports are local.
def render_pages(input_path, dataset_id, max_pages, image_size):
    """Rasterize documents into a page archive with source and page metadata."""
    import json
    from contextlib import closing
    from io import BytesIO
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from zipfile import ZIP_STORED, ZipFile

    import pypdfium2 as pdfium
    from clearml import Dataset, Task
    from PIL import Image, ImageDraw, ImageFont, ImageOps

    max_pages, image_size = int(max_pages), int(image_size)
    if max_pages < 1 or image_size < 1:
        raise ValueError("max_pages and image_size must be positive")

    task = Task.current_task()
    suffixes = {".pdf", ".png", ".jpg", ".jpeg"}
    with TemporaryDirectory() as directory:
        work = Path(directory)
        if dataset_id:
            source = Path(Dataset.get(dataset_id=dataset_id).get_local_copy())
        elif input_path:
            source = Path(input_path)
        else:
            source = work / "delivery-note.pdf"
            demo_pages = []
            for title, lines in (
                ("Delivery note", ["Order number DEMO-0142", "Destination Cedar Library", "Boxes 3"]),
                ("Delivery checklist", ["Confirm three boxes.", "Sign the delivery receipt."]),
            ):
                image = Image.new("RGB", (800, 1000), "white")
                draw = ImageDraw.Draw(image)
                draw.text((60, 70), title, fill="black", font=ImageFont.load_default(size=48))
                for index, line in enumerate(lines):
                    draw.text((60, 175 + index * 60), line, fill="black", font=ImageFont.load_default(size=32))
                demo_pages.append(image)
            demo_pages[0].save(source, save_all=True, append_images=demo_pages[1:])

        root = source if source.is_dir() else source.parent
        files = sorted(source.rglob("*")) if source.is_dir() else [source]
        documents = [path for path in files if path.is_file() and path.suffix.lower() in suffixes]
        if not documents:
            raise ValueError(f"No PDF, PNG or JPEG documents found at {source}")

        archive_path = work / "page-images.zip"
        manifest = []

        def add_page(archive, image, document, page_number):
            filename = f"page-{len(manifest) + 1:06d}.png"
            buffer = BytesIO()
            image.save(buffer, format="PNG")
            archive.writestr(filename, buffer.getvalue())
            manifest.append({"document": document, "page": page_number, "image": filename})

        with ZipFile(archive_path, "w", compression=ZIP_STORED) as archive:
            for path in documents:
                document = path.relative_to(root).as_posix()
                if path.suffix.lower() == ".pdf":
                    with closing(pdfium.PdfDocument(path)) as pdf:
                        if len(manifest) + len(pdf) > max_pages:
                            raise ValueError(f"Input exceeds the {max_pages}-page limit at {document}")
                        for index in range(len(pdf)):
                            with closing(pdf[index]) as page:
                                scale = image_size / max(page.get_size())
                                with closing(page.render(scale=scale)) as bitmap:
                                    add_page(archive, bitmap.to_pil().convert("RGB"), document, index + 1)
                else:
                    if len(manifest) >= max_pages:
                        raise ValueError(f"Input exceeds the {max_pages}-page limit at {document}")
                    with Image.open(path) as opened:
                        rgba = ImageOps.exif_transpose(opened).convert("RGBA")
                        rgba.thumbnail((image_size, image_size), Image.Resampling.LANCZOS)
                        image = Image.new("RGB", rgba.size, "white")
                        image.paste(rgba, mask=rgba.getchannel("A"))
                        add_page(archive, image, document, 1)
            if not manifest:
                raise ValueError("The input has no pages to process")
            archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False))

        if not task.upload_artifact("page_images", archive_path, wait_on_upload=True):
            raise RuntimeError("Could not upload the rendered pages")
    print(f"Rendered {len(manifest)} pages from {len(documents)} documents")


def extract_pages(page_images_url, model_id, model_revision, device, max_new_tokens):
    """Run Granite-Docling on each page and convert its DocTags to Markdown."""
    import json
    from io import BytesIO
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from time import perf_counter
    from zipfile import ZipFile

    import torch
    from clearml import StorageManager, Task
    from docling_core.types.doc import DoclingDocument
    from docling_core.types.doc.document import DocTagsDocument
    from PIL import Image
    from transformers import AutoModelForImageTextToText, AutoProcessor

    archive_path = StorageManager.get_local_copy(page_images_url, extract_archive=False)
    if not archive_path:
        raise RuntimeError("Could not download the rendered pages")

    max_new_tokens = int(max_new_tokens)
    if max_new_tokens < 1:
        raise ValueError("max_new_tokens must be positive")
    if device == "auto":
        device = "cuda" if torch.cuda.is_available() else "cpu"
    if device == "cuda" and not torch.cuda.is_available():
        raise RuntimeError("CUDA was requested but PyTorch cannot see a GPU")
    if device == "cpu":
        torch.set_num_threads(min(torch.get_num_threads(), 4))
    dtype = torch.bfloat16 if device == "cuda" and torch.cuda.is_bf16_supported() else torch.float32
    processor = AutoProcessor.from_pretrained(model_id, revision=model_revision)
    model = AutoModelForImageTextToText.from_pretrained(
        model_id, revision=model_revision, dtype=dtype, attn_implementation="sdpa"
    ).to(device).eval()
    prompt = processor.apply_chat_template(
        [{"role": "user", "content": [{"type": "image"}, {"type": "text", "text": "Convert this page to docling."}]}],
        add_generation_prompt=True,
        tokenize=False,
    )

    task = Task.current_task()
    logger = task.get_logger()
    print(f"Running {model_id} on {device}")
    with ZipFile(archive_path) as archive, TemporaryDirectory() as directory:
        manifest = json.loads(archive.read("manifest.json"))
        predictions = Path(directory) / "predictions.jsonl"
        with predictions.open("w", encoding="utf-8") as output:
            for index, page in enumerate(manifest, start=1):
                started = perf_counter()
                with Image.open(BytesIO(archive.read(page["image"]))) as image:
                    inputs = processor(text=prompt, images=[image], return_tensors="pt").to(device, dtype=dtype)
                    with torch.inference_mode():
                        # The checkpoint disables caching, which recomputes the page context for each token.
                        sequence = model.generate(
                            **inputs, max_new_tokens=max_new_tokens, do_sample=False, use_cache=True
                        )
                    generated = sequence[0, inputs.input_ids.shape[1]:]
                    doctags = processor.decode(generated, skip_special_tokens=False).lstrip()
                    tags = DocTagsDocument.from_doctags_and_image_pairs([doctags], [image])
                    document = DoclingDocument.load_from_doctags(tags, document_name=page["document"])
                    markdown = document.export_to_markdown().strip()

                elapsed = perf_counter() - started
                record = {
                    "document": page["document"], "page": page["page"], "markdown": markdown,
                    "generated_tokens": len(generated), "hit_token_limit": len(generated) >= max_new_tokens,
                }
                output.write(json.dumps(record, ensure_ascii=False) + "\n")
                logger.report_scalar("inference", "seconds per page", value=elapsed, iteration=index)
                print(f"Processed page {index}/{len(manifest)} in {elapsed:.2f}s", flush=True)

        if not task.upload_artifact("page_predictions", predictions, wait_on_upload=True):
            raise RuntimeError("Could not upload page predictions")


def publish_documents(predictions_url):
    """Publish a Markdown report, page-level JSONL, and extraction counts."""
    import json
    from pathlib import Path
    from shutil import copyfile
    from tempfile import TemporaryDirectory

    from clearml import StorageManager, Task

    local_path = StorageManager.get_local_copy(predictions_url, extract_archive=False)
    if not local_path:
        raise RuntimeError("Could not download page predictions")
    predictions = Path(local_path)
    task = Task.current_task()
    counts = {"pages": 0, "empty pages": 0, "pages at token limit": 0}
    documents = set()
    with TemporaryDirectory() as directory:
        report = Path(directory) / "documents.md"
        page_records = Path(directory) / "pages.jsonl"
        copyfile(predictions, page_records)
        with predictions.open(encoding="utf-8") as rows, report.open("w", encoding="utf-8") as markdown:
            for row in rows:
                page = json.loads(row)
                documents.add(page["document"])
                counts["pages"] += 1
                counts["empty pages"] += not page["markdown"]
                counts["pages at token limit"] += page["hit_token_limit"]
                markdown.write(f"## {page['document']} · page {page['page']}\n\n{page['markdown']}\n\n")

        if not task.upload_artifact("documents_markdown", report, wait_on_upload=True):
            raise RuntimeError("Could not upload the Markdown report")
        if not task.upload_artifact("pages_jsonl", page_records, wait_on_upload=True):
            raise RuntimeError("Could not upload the JSONL report")

    counts["documents"] = len(documents)
    for name, value in counts.items():
        task.get_logger().report_scalar("extraction", name, value=value, iteration=0)
    print(f"Published {counts['pages']} pages across {counts['documents']} documents")


def run_pipeline(args):
    from clearml import PipelineController, Task

    pipe = PipelineController(
        name="Document processing with Granite-Docling", project=args.project, version="1.0.0",
        pool_frequency=0.05, add_pipeline_tags=True, output_uri=args.output_uri,
    )
    for name, value in {
        "input_path": str(args.input.resolve()) if args.input else "",
        "dataset_id": args.dataset_id or "",
        "max_pages": args.max_pages,
        "image_size": args.image_size,
        "model_id": MODEL_ID,
        "model_revision": MODEL_REVISION,
        "device": args.device,
        "max_new_tokens": args.max_new_tokens,
    }.items():
        pipe.add_parameter(name, value)

    requirements = Path(__file__).with_name("requirements.txt").read_text(encoding="utf-8").splitlines()
    step_options = {"packages": requirements, "auto_connect_frameworks": False}
    pipe.add_function_step(
        name="render_pages", function=render_pages, task_type="data_processing",
        function_kwargs={
            "input_path": "${pipeline.input_path}", "dataset_id": "${pipeline.dataset_id}",
            "max_pages": "${pipeline.max_pages}", "image_size": "${pipeline.image_size}",
        }, **step_options,
    )
    pipe.add_function_step(
        name="extract_pages", function=extract_pages, task_type="inference",
        function_kwargs={
            "page_images_url": "${render_pages.artifacts.page_images.url}",
            "model_id": "${pipeline.model_id}", "model_revision": "${pipeline.model_revision}",
            "device": "${pipeline.device}", "max_new_tokens": "${pipeline.max_new_tokens}",
        }, **step_options,
    )
    pipe.add_function_step(
        name="publish_documents", function=publish_documents, task_type="data_processing",
        function_kwargs={"predictions_url": "${extract_pages.artifacts.page_predictions.url}"},
        monitor_artifacts=list(OUTPUT_ARTIFACTS), **step_options,
    )

    if args.queue:
        pipe.set_default_execution_queue(args.queue)
    try:
        pipe.start_locally(run_pipeline_steps_locally=not args.queue)
    except KeyboardInterrupt:
        if pipe.is_running():
            pipe.stop(mark_aborted=True)
        raise
    if not pipe.is_successful():
        raise RuntimeError(f"Pipeline failed. Inspect ClearML run {pipe.id} for step logs.")
    if args.output_dir:
        publish_task = Task.get_task(task_id=pipe.get_pipeline_dag()["publish_documents"].executed)
        destination = args.output_dir / pipe.id
        destination.mkdir(parents=True, exist_ok=True)
        for name, filename in OUTPUT_ARTIFACTS.items():
            local_path = publish_task.artifacts[name].get_local_copy()
            if not local_path:
                raise RuntimeError(f"Could not download {name} from run {pipe.id}")
            copyfile(local_path, destination / filename)
        print(f"Downloaded Markdown and JSONL to {destination}")
    print(f"Completed ClearML run {pipe.id}")


def positive_int(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return number


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--input", type=Path, help="PDF/image file or directory (defaults to a synthetic PDF)")
    source.add_argument("--dataset-id", help="use a published ClearML Dataset as input")
    parser.add_argument("--project", default="Document VLM Examples", help="ClearML project name")
    parser.add_argument("--queue", help="run steps on an existing ClearML Agent queue")
    parser.add_argument(
        "--device", choices=("auto", "cpu", "cuda"), default="cpu", help="inference device (default %(default)s)"
    )
    parser.add_argument("--max-pages", type=positive_int, default=8, help="maximum pages across the run")
    parser.add_argument("--image-size", type=positive_int, default=1600, help="longest page side in pixels")
    parser.add_argument("--max-new-tokens", type=positive_int, default=1024, help="generation limit per page")
    parser.add_argument("--output-uri", help="override the configured ClearML artifact destination")
    parser.add_argument("--output-dir", type=Path, help="also download the reports into a folder named by run ID")
    args = parser.parse_args()
    if args.input and not args.input.exists():
        parser.error(f"input does not exist: {args.input}")
    if args.input and args.queue:
        parser.error("use --dataset-id to make your documents available to an Agent queue")
    run_pipeline(args)


if __name__ == "__main__":
    main()
