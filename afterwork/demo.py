"""A real offline job with a known human edit and an unregistered arrival."""

import io
import tempfile
from importlib.resources import files
from pathlib import Path

from . import jobs, vault
from .finish import finish, verify_all
from .receipt import report


def art(name):
    path = files("afterwork").joinpath("ferry")
    for part in name.split("/"):
        path = path.joinpath(part)
    return path.read_bytes()


def demo(home, show=False):
    with tempfile.TemporaryDirectory(prefix="afterwork-demo-") as directory:
        project = Path(directory).resolve()
        job = jobs.create(home, project, "Afterwork demo")

        def put(role, name, content, why):
            return Path(jobs.write(job, role, name, io.BytesIO(content), why))

        image = art("assets/route.svg")
        for name in ("index.html", "style.css", "assets/route.svg"):
            put("deliver", name, art(name), "可单独打开的船期表")
        put("draft", "east.svg", art("east.svg"), "旧地图的航线用作船尾白浪")
        put("scratch", "layout-check.txt", b"1240 x 600\n", "量取画面比例")
        put("scratch", "preview.svg", image, "交稿前的临时看样")
        marked = put("scratch", "proof.svg", image, "另一份同内容的看样")
        # Simulate somebody editing one original and adding another document.
        gulls = b"""<g fill="none" stroke="#12282d" stroke-linecap="round">
        <path stroke-width="5" d="M732 137 Q755 128 772 148 Q785 125 807 126"/>
        <path stroke-width="4" d="M793 166 Q809 164 820 175 Q829 163 846 162"/>
        </g>"""
        marked.write_bytes(image.replace(b"</svg>", gulls + b"</svg>"))
        incoming = job / "tmp" / "note.txt"
        incoming.write_text("参考记录。末班船到岸时有两只鸥。\n", encoding="utf-8")
        result = finish(job)
        if result["state"] != "closed":
            raise jobs.Problem("样例未完成 · " + str(result["problems"]))
        verify_all(job)
        if (
            set(result["kept"]) != {"tmp/proof.svg", "tmp/note.txt"}
            or gulls not in marked.read_bytes()
            or not incoming.exists()
            or (job / "tmp/preview.svg").exists()
            or (job / "out/assets/route.svg").read_bytes() != image
        ):
            raise jobs.Problem("样例验收失败，原任务留在 " + str(job))
        restored = project / "found.svg"
        vault.restore(job, "drafts/east.svg", restored)
        if restored.read_bytes() != art("east.svg"):
            raise jobs.Problem("样例对照稿恢复不一致")
        vault.restore(job, "tmp/preview.svg", project / "preview.svg", recycle=True)
        if (project / "preview.svg").read_bytes() != image:
            raise jobs.Problem("样例临时副本恢复不一致")
        receipt = report(job, show, images=(image, restored.read_bytes(), marked.read_bytes()))
        return {**result, "report": str(receipt)}
