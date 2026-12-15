"""Render original demo examples using TeX Live, Poppler, and Pillow."""
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from PIL import Image, ImageChops, ImageOps

SAMPLES = {
    "energy": ("Mass–energy equivalence", r"E=mc^{2}"),
    "fraction": ("Fraction and radical", r"\frac{a+b}{\sqrt{x}}"),
    "integral": ("Definite integral", r"\int_{0}^{1}x^{2}\,dx=\frac{1}{3}"),
    "quadratic": ("Quadratic formula", r"x=\frac{-b\pm\sqrt{b^{2}-4ac}}{2a}"),
    "sum": ("Summation", r"\sum_{k=1}^{n}k=\frac{n(n+1)}{2}"),
    "matrix": ("Matrix", r"\begin{pmatrix}1&2\\3&4\end{pmatrix}"),
}
DESTINATION = Path(__file__).resolve().parent / "static"


def main():
    annotations = []
    with TemporaryDirectory() as directory:
        work = Path(directory)
        for name, (label, latex) in SAMPLES.items():
            (work / "formula.tex").write_text(
                r"\documentclass[12pt]{article}\usepackage{amsmath}\pagestyle{empty}\begin{document}\["
                + latex + r"\]\end{document}"
            )
            subprocess.run(["pdflatex", "-halt-on-error", "formula.tex"], cwd=work,
                           check=True, stdout=subprocess.DEVNULL)
            subprocess.run(["pdftoppm", "-gray", "-r", "180", "-png", "-singlefile", "formula.pdf", "formula"],
                           cwd=work, check=True)
            with Image.open(work / "formula.png") as rendered:
                image = rendered.convert("L")
                crop = ImageChops.invert(image).point(lambda px: 255 if px > 30 else 0).getbbox()
                image = ImageOps.expand(image.crop(crop), border=10, fill=255)
                file = f"samples/{name}.png"
                image.save(DESTINATION / file)
            annotations.append({"image": file, "label": label, "latex": latex})
    (DESTINATION / "annotations.jsonl").write_text("".join(json.dumps(row) + "\n" for row in annotations))


if __name__ == "__main__":
    main()
