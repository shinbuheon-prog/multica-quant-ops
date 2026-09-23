#!/usr/bin/env python3
"""공유 정본 페이지를 목업 기준선으로 찍고, 가로 넘침을 잰다.

## 왜 iframe 안에서 찍나

`--window-size=390`으로 창을 줄이면 Chromium 헤드리스는 **레이아웃 뷰포트를 485px로 잡는다.**
그래서 페이지는 멀쩡한데 스크린샷만 잘려 보이고, 2026-09-23에 그걸 두 번 버그로 잘못 짚었다.
폭을 정확히 박으려면 **정해진 폭의 iframe 안에** 페이지를 띄우고 그 안에서 재야 한다.

## 무엇을 내나

    <out>/<label>_desktop.png        1280폭 · 접은 판 · 페이지 전체
    <out>/<label>_phone.png          390폭  · 접은 판 · 페이지 전체
    <out>/<label>_phone_open.png     390폭  · 접이 상자를 전부 편 판
    <out>/<label>_probe.json         폭별 clientWidth·scrollWidth·상자 밖 넘침·본문 높이

PNG는 128색으로 줄여 저장한다 — 글자 위주 페이지라 눈으로 보기에 차이가 없고,
기준선을 레포에 둘 수 있을 만큼 작아진다.

## 쓰는 법

    python3 tools/shoot_share_page.py --label 2026-09-23_v6
    python3 tools/shoot_share_page.py --label 2026-09-23_v7 --compare 2026-09-23_v6

`--compare`를 주면 두 판을 나란히 붙인 `<label>_vs_<기준>_phone.png`도 낸다.
Chromium이 없으면 **멈추고 알린다** — 목업 절차를 지어내지 않는다(`.claude/commands/mockup.md`).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PAGE = REPO / "share" / "개인데이터태깅_정본.html"
OUT = REPO / "docs" / "mockups" / "개인데이터태깅"

CHROME_CANDIDATES = (
    os.environ.get("CHROME_BIN", ""),
    "/opt/pw-browsers/chromium-1194/chrome-linux/chrome",
    "/opt/pw-browsers/chromium/chrome-linux/chrome",
    shutil.which("chromium") or "",
    shutil.which("chromium-browser") or "",
    shutil.which("google-chrome") or "",
)

SKELETON = (
    '<!doctype html><html lang="ko"><head><meta charset="utf-8">'
    '<meta name="viewport" content="width=device-width,initial-scale=1">'
    "<title>preview</title></head><body>\n{body}\n</body></html>"
)

# 프로브 — 표식 문자열은 쪼개 둔다. 소스에 통째로 있으면 --dump-dom이 스크립트 본문을 잡는다.
PROBE = """<!doctype html><html><head><meta charset="utf-8"><style>
html,body{{margin:0;background:#555}} iframe{{width:{w}px;height:1400px;border:0;display:block}}
</style></head><body><pre id="out"></pre><iframe id="f" src="{src}"></iframe><script>
var MARK = 'P' + 'ROBE::';
window.addEventListener('load', function(){{ setTimeout(function(){{
  var d = document.getElementById('f').contentDocument, box = document.getElementById('out');
  if (!d) {{ box.textContent = MARK + JSON.stringify({{error: 'contentDocument null'}}); return; }}
  var de = d.documentElement;
  function inScroll(el){{ for (var n = el; n && n !== d.body; n = n.parentElement) {{
      var cs = d.defaultView.getComputedStyle(n);
      if (cs.overflowX === 'auto' || cs.overflowX === 'scroll') return true; }} return false; }}
  var over = 0;
  Array.prototype.forEach.call(d.querySelectorAll('*'), function(el){{
    var r = el.getBoundingClientRect();
    if ((r.right > de.clientWidth + 0.6 || r.left < -0.6) && !inScroll(el)) over++; }});
  box.textContent = MARK + JSON.stringify({{clientWidth: de.clientWidth, scrollWidth: de.scrollWidth,
    overflow: over, height: d.body.scrollHeight, sections: d.querySelectorAll('section').length}});
}}, 1500); }});
</script></body></html>"""

SHOT = """<!doctype html><html><head><meta charset="utf-8"><style>
html,body{{margin:0;background:#3a3d44;overflow:hidden}}
iframe{{width:{w}px;height:{h}px;border:0;display:block;background:#fff}}
</style></head><body><iframe src="{src}" scrolling="no"></iframe></body></html>"""


def find_chrome() -> str:
    for path in CHROME_CANDIDATES:
        if path and Path(path).is_file() and os.access(path, os.X_OK):
            return path
    raise SystemExit(
        "Chromium을 찾지 못했습니다. CHROME_BIN 환경변수로 경로를 주십시오. "
        "없으면 목업을 찍을 수 없으니 여기서 멈춥니다."
    )


def _run(chrome: str, args: list[str]) -> str:
    base = [chrome, "--headless=new", "--no-sandbox", "--disable-gpu",
            "--allow-file-access-from-files", "--hide-scrollbars"]
    done = subprocess.run(base + args, capture_output=True, text=True, timeout=180)
    return done.stdout


def probe(chrome: str, work: Path, preview: Path, width: int) -> dict[str, object]:
    page = work / f"probe_{width}.html"
    page.write_text(PROBE.format(w=width, src=preview.name), encoding="utf-8")
    dom = _run(chrome, ["--virtual-time-budget=6000", "--window-size=1600,1500",
                        "--dump-dom", page.as_uri()])
    m = re.search(r"PROBE::(\{.*?\})", dom)
    if not m:
        raise SystemExit(f"{width}폭 프로브가 결과를 못 냈습니다")
    return json.loads(m.group(1).replace("&quot;", '"'))


def shoot(chrome: str, work: Path, preview: Path, width: int, height: int, dest: Path) -> None:
    page = work / f"shot_{width}_{preview.stem}.html"
    page.write_text(SHOT.format(w=width, h=height, src=preview.name), encoding="utf-8")
    raw = work / f"raw_{dest.name}"
    _run(chrome, ["--virtual-time-budget=5000", f"--window-size={width},{height}",
                  f"--screenshot={raw}", page.as_uri()])
    if not raw.is_file():
        raise SystemExit(f"{dest.name}을 찍지 못했습니다")
    _shrink(raw, dest)


def _shrink(src: Path, dest: Path) -> None:
    try:
        from PIL import Image
    except ImportError:  # PIL이 없으면 줄이지 않고 그대로 옮긴다
        shutil.copyfile(src, dest)
        return
    with Image.open(src) as im:
        im.convert("RGB").quantize(colors=128).save(dest, optimize=True)


def side_by_side(left: Path, right: Path, dest: Path) -> None:
    from PIL import Image

    with Image.open(left) as a, Image.open(right) as b:
        a, b = a.convert("RGB"), b.convert("RGB")
        gap = 24
        canvas = Image.new("RGB", (a.width + b.width + gap, max(a.height, b.height)), (58, 61, 68))
        canvas.paste(a, (0, 0))
        canvas.paste(b, (a.width + gap, 0))
        canvas.quantize(colors=128).save(dest, optimize=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--page", type=Path, default=PAGE)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--label", required=True, help="예: 2026-09-23_v6 — 날짜와 발행 버전")
    ap.add_argument("--compare", help="나란히 붙일 기준선 label")
    args = ap.parse_args(argv)

    chrome = find_chrome()
    body = args.page.read_text(encoding="utf-8")
    args.out.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        closed = work / "preview.html"
        opened = work / "preview_open.html"
        closed.write_text(SKELETON.format(body=body), encoding="utf-8")
        opened.write_text(SKELETON.format(
            body=body.replace('<details class="fold">', '<details class="fold" open>')), encoding="utf-8")

        result: dict[str, object] = {}
        for width, name, src in ((1280, "desktop", closed), (390, "phone", closed),
                                 (390, "phone_open", opened)):
            p = probe(chrome, work, src, width)
            result[name] = p
            height = min(int(p["height"]) + 40, 32000)
            shoot(chrome, work, src, width, height, args.out / f"{args.label}_{name}.png")

    (args.out / f"{args.label}_probe.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    ng = 0
    for name, p in result.items():
        over = int(p["overflow"])
        wide = int(p["scrollWidth"]) > int(p["clientWidth"])
        flag = "NG" if (over or wide) else "OK"
        ng += flag == "NG"
        print(f"  {flag}  {name:<11} 폭 {p['clientWidth']}/{p['scrollWidth']} · 상자 밖 넘침 {over} · "
              f"높이 {p['height']}px · 절 {p['sections']}")

    if args.compare:
        left = args.out / f"{args.compare}_phone.png"
        if not left.is_file():
            raise SystemExit(f"기준선 {left.name}이 없습니다")
        dest = args.out / f"{args.label}_vs_{args.compare}_phone.png"
        side_by_side(left, args.out / f"{args.label}_phone.png", dest)
        print(f"  나란히: {dest.relative_to(REPO)}")

    print("OK" if not ng else f"NG {ng}건 — 가로로 넘치는 것이 있습니다")
    return 1 if ng else 0


if __name__ == "__main__":
    sys.exit(main())
