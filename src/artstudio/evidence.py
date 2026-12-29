"""Match verified receipt files by declared capture conditions, never directory order."""
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image

from .project import check, local, read
from .proof import changed_controls, stats

IDENTITY = ("role", "view", "environment", "state")
OPTIONAL = ("camera", "color_space", "exposure")
BUILTIN = {"asset/A.png": "기준광 A", "asset/B.png": "약한 주광 B", "design/preview.png": "편집 시안",
           "asset/basecolor.png": "기본색", "asset/normal.png": "노멀", "asset/orm.png": "ORM"}
PNG_ERRORS = (ValueError, SyntaxError, OSError, EOFError, Image.DecompressionBombError)


def identity(label):
    check(isinstance(label, dict) and set(IDENTITY) <= label.keys() <= set(IDENTITY + OPTIONAL)
          and all(isinstance(v, str) and 0 < len(v) <= 160 and v == v.strip() for v in label.values()),
          "검수 자료마다 role, view, environment, state를 1~160자의 문자열로 지정하세요.")
    return tuple(label[k] for k in IDENTITY)


def register(folder, files, source, *, preview=None, labels=None):
    """Validate every PNG, including the source. Only an evidence file can be the preview."""
    labels = {} if labels is None else labels
    paths = {Path(name).name: name for name in files if name != source}
    check(isinstance(labels, dict) and labels.keys() <= paths.keys(), "제출한 증거 파일명으로 조건을 지정하세요.")
    for label in labels.values():
        identity(label)
    images = [name for name in files if name.lower().endswith(".png")]
    for name in images:
        path = local(folder, name)
        try:
            with Image.open(path, formats=["PNG"]) as im:
                im.verify()
            with Image.open(path, formats=["PNG"]) as im:
                for frame in range(im.n_frames):
                    im.seek(frame)
                    im.load()
        except PNG_ERRORS as error:
            raise ValueError("해독할 수 없는 PNG: " + name) from error
    if preview is None:
        selected = next((name for name in images if name != source), None)
    else:
        check(isinstance(preview, str) and paths.get(preview) in images, "제출한 PNG 증거 중 대표를 지정하세요.")
        selected = paths[preview]
    return dict(preview=selected, labels={paths[k]: v for k, v in labels.items()})


def _frame(path):
    # Pillow can expose 16-bit truecolor as RGB8. Check IHDR before decoding.
    with path.open("rb") as stream:
        check(stream.read(26)[24:26] in (b"\x08\x02", b"\x08\x06"), "RGB8·RGBA8 단일 프레임만 비교 가능")
        stream.seek(0)
        with Image.open(stream, formats=["PNG"]) as im:
            check(im.n_frames == 1 and "transparency" not in im.info, "애니메이션·투명색 PNG는 별도 확인 필요")
            return np.asarray(im)


def _catalog(folder, receipt):
    checks, files = receipt["checks"], receipt["files"]
    labels = checks.get("labels", {})
    builtin = "triangles" in checks
    report = read(local(folder, "asset/report.json")) if builtin and "asset/report.json" in files else {}
    catalog = {}
    for name in files:
        key, controls = None, {}
        if name == receipt["source"]:
            label = "편집 원본"
        elif builtin and name in BUILTIN:
            key = (name,)
            label = BUILTIN[name]
            if name in ("asset/A.png", "asset/B.png"):
                controls = {k: report[k] for k in ("camera", "lights_A", "view_transform", "exposure", "gamma",
                                                    "look", "world_color") if k in report}
                if name == "asset/B.png":
                    controls["key_energy_B_w"] = report.get("key_energy_B_w")
            elif name == "design/preview.png":
                controls = {"form": receipt["design"]["form"]}
            else:
                controls = {"encoding": report.get("maps", {}).get(Path(name).name)}
        elif name in labels:
            key = identity(labels[name])
            label = " · ".join(key)
            controls = {k: labels[name][k] for k in OPTIONAL if k in labels[name]}
        else:
            label = "조건 미지정" if name.lower().endswith(".png") else "기타 파일"
        catalog[name] = (key, label, controls)
    return catalog


def _measure(x, y, left, right, a, b):
    if not all(name.lower().endswith(".png") for name in (left, right)):
        return None, "PNG 외 자료는 파일 지문만 확인"
    if a[0] and b[0] and a[0] != b[0]:
        return None, "역할·구도·환경·상태 불일치"
    if a[0] and b[0]:
        changed = changed_controls(a[2], b[2])
        if changed:
            return None, "촬영·인코딩 조건 불일치: " + ", ".join(sorted(changed))
    p, q = local(x, left), local(y, right)
    try:
        one, two = _frame(p), _frame(q)
    except PNG_ERRORS as error:
        return None, str(error) if isinstance(error, ValueError) else "PNG 해독 실패"
    if one.shape[:2] != two.shape[:2]:
        return None, "이미지 크기 불일치"
    if one.shape[2] != two.shape[2]:
        return None, "RGB·RGBA 채널 불일치"
    return stats(one, two, details=True), None


def compare(x, y, receipt_a, receipt_b, *, pair=None):
    left, right = receipt_a["files"], receipt_b["files"]
    files = [dict(path=name, change="added" if name not in left else "removed" if name not in right
                  else "same" if left[name] == right[name] else "modified")
             for name in sorted(left.keys() | right.keys())]
    a, b = _catalog(x, receipt_a), _catalog(y, receipt_b)
    pairs = []
    result = dict(files=files, pairs=pairs, compared=0)
    previews = tuple("asset/A.png" if "triangles" in r["checks"] else r["checks"].get("preview")
                     for r in (receipt_a, receipt_b))

    def match(l, r):
        metrics, reason = _measure(x, y, l, r, a[l], b[r])
        pairs.append(dict(left=l, right=r, label=("지정 · " if pair else "") + a[l][1],
                          metrics=metrics, reason=reason))
        if metrics:
            result["compared"] += 1
            if previews == (l, r):
                result["image_difference_scope"] = dict(left=l, right=r, channels="RGB",
                                                        note="대표 한 쌍의 RGB만 집계 · 알파와 추가 자료는 pairs 참조")
                result["image_difference"] = dict(rgb_mad=round(metrics["rgb_mad"], 3), change_pct=metrics["change_pct"])
        del a[l], b[r]

    counts = [Counter(k for k, _, _ in rows.values() if k) for rows in (a, b)]
    if pair is not None:
        check(isinstance(pair, (tuple, list)) and len(pair) == 2
              and all(isinstance(n, str) and n in r["files"] and n != r["source"]
                      for n, r in zip(pair, (receipt_a, receipt_b))), "두 작업에서 검증된 증거 경로를 지정하세요.")
        match(*pair)
    else:
        targets = {key: name for name, (key, _, _) in b.items() if key and counts[1][key] == 1}
        for name in sorted(a):
            key = a[name][0]
            if key in targets and counts[0][key] == 1:
                match(name, targets[key])
    for side, rows in enumerate((a, b)):
        for name, (key, label, _) in rows.items():
            if not name.lower().endswith(".png") or name == (receipt_a, receipt_b)[side]["source"]:
                reason = "파일 지문만 확인"
            elif pair:
                reason = "지정한 비교 범위 밖"
            elif not key:
                reason = "촬영 조건 미지정 · 수동으로 쌍 선택 가능"
            elif any(c[key] > 1 for c in counts):
                reason = "조건 중복 · 수동으로 쌍 선택 필요"
            else:
                reason = "대응하는 역할·구도·환경·상태의 자료 없음"
            pairs.append(dict(left=name if side == 0 else None, right=name if side else None,
                              label=label, metrics=None, reason=reason))
    return result
