# Document processing with ClearML and Granite-Docling

This example converts PDFs, PNGs, and JPEGs to Markdown using the
[Granite-Docling 258M model](https://huggingface.co/ibm-granite/granite-docling-258M).
ClearML tracks the pipeline parameters, individual steps, metrics, and output files.

| ClearML step | Work and output |
| --- | --- |
| `render_pages` | Rasterizes PDF pages and normalizes images. Uploads a ZIP with the page images and a manifest that records each source document and page number. |
| `extract_pages` | Loads the pinned model once, converts each page to DocTags and then Markdown, and reports inference time per page. |
| `publish_documents` | Publishes `documents_markdown` and `pages_jsonl` and reports counts for documents, pages, empty extractions, and pages at the generation limit. |

## Run the sample

Run these commands from the repository root in a Python 3.10+ environment with
your existing ClearML SDK configuration. The first run downloads the model from
Hugging Face to the local model cache.
For a TonOps project using RustFS, configure the SDK's S3 access as shown in the
[storage setup](../../README.md#start-with-docker-compose).

```bash
python -m pip install -r examples/document_vlm/requirements.txt
python examples/document_vlm/pipeline.py --output-dir /tmp/document-vlm
```

With no input argument, the pipeline generates a synthetic two-page delivery
note. By default, the controller and steps run on your machine and the VLM uses
the CPU. Pass `--device auto` to use CUDA when available or `--device cuda` to
require it.

Open **Pipelines** in ClearML and find **Document processing with Granite-Docling**
under **Document VLM Examples**. The `publish_documents` step has both output
artifacts and extraction counts. With `--output-dir`, the CLI also downloads
`documents.md` and `pages.jsonl` into a subfolder named by the ClearML run ID.
Each JSONL row records the source filename, one-based page number, Markdown,
generated token count, and whether generation reached its token limit.

## Process your documents

```bash
python examples/document_vlm/pipeline.py \
  --input /path/to/documents \
  --max-pages 32 \
  --output-dir /tmp/document-vlm
```

`--input` accepts a single supported file or a directory scanned recursively.
The default limit is eight pages across the entire run. Larger inputs require a
higher `--max-pages` value. Increase `--max-new-tokens` if pages reach the
generation limit. Review the output on your own documents to gauge extraction
quality.

To use an existing ClearML Agent queue, pass a published ClearML Dataset ID so
the worker can retrieve the input files.

```bash
python examples/document_vlm/pipeline.py \
  --dataset-id YOUR_PUBLISHED_DATASET_ID \
  --queue YOUR_QUEUE \
  --device cuda
```

Use an active worker with a compatible PyTorch installation and access to both
the model and your ClearML artifact storage. Pass `--output-uri` to override the
configured artifact destination. Rendered page images and extracted text are
stored in ClearML artifacts.
