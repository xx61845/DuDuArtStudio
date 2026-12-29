"""Compare measured evidence with explicit requirements. No aesthetic verdicts."""
from .evidence import identity, IDENTITY
from .project import check


WARNINGS = {
    "meshes_merged":"여러 메시를 병합했습니다. 부품을 독립적으로 돌릴 수 없습니다.",
    "pivot_changed":"원본 피벗과 출력 원점이 다릅니다.",
    "material_slots_replaced":"기존 슬롯을 단일 재질로 대체했습니다.",
    "uv_rebuilt":"출력 UV를 다시 만들었습니다.",
    "non_static_data":"정적 출력에서 제외될 수 있는 정보가 있습니다.",
    "inverted_faces_suspected":"폐쇄형 메시의 면 방향이 반전됐을 수 있습니다.",
    "inconsistent_winding":"면 방향이 일관되지 않습니다.",
    "orientation_unverified":"열린 면 또는 복잡한 구조의 방향을 직접 확인하세요.",
    "dimensions_changed":"FBX 재개방 시 치수가 다릅니다.",
}


def guard_static(order):
    check(not order.get("requirements",{}).get("preserve"),
          "최종 FBX의 필수 보존 조건을 지원하지 않습니다. 외부 제작 후 submit으로 제출하세요.")


def assess(order, result):
    if "requirements" not in order:
        return dict(summary="과거 기록 · 검사 범위 일부만 확인 가능",items=[],warnings=[])
    items = []
    def flag(name,status,reason,*evidence):
        items.append(dict(name=name,status=status,reason=reason,evidence=list(evidence)))

    req, checks = order["requirements"],result["checks"]
    check(checks.get("labels",{}).keys() <= result["files"].keys()-{result["source"]},
          "등록하지 않은 증거 경로입니다.")
    static = checks.get("static",{})
    camera = checks.get("capture",{}).get("camera",{})
    flag("제출 파일 무결성","met","등록한 모든 파일의 지문 일치","result.json")
    if "research" in req:
        study = req["research"]
        comparison = study["comparison"]
        flag("자료 선택 · "+study["target"],"unverified",
             "출처와 사용 범위를 검토하고 실제 반영 여부를 확인하세요. "+study["apply"],"brief.json")
        if "unavailable" in comparison:
            flag("대표 화면 대조","unverified","미비교 · "+comparison["unavailable"],"brief.json")
        else:
            flag("대표 화면 대조","unverified","기록한 조건과 시각적 차이를 확인하세요. "+comparison["conditions"],
                 comparison["reference"],comparison["candidate"])
    if order.get("view"):
        flag("참고 구도 · "+order["view"],"met","확정 명세에 연결 · 실제 촬영과 별도","brief.json")
    if static:
        flag("정적 FBX","met" if static.get("reopened") else "unverified",
             "출력 FBX 재개방" if static.get("reopened") else "재개방 기록 없음","asset/report.json")
        flag("가공 메시 UV","met" if checks["uv_overlap"]==checks["uv_collapsed"]==0 else "unmet",
             f"겹침 {checks['uv_overlap']} · 퇴화 {checks['uv_collapsed']}","asset/report.json")
    if order.get("radio"):
        wanted = order["radio"]["knobs"]
        controls = checks.get("controls")
        if controls is None:
            flag("원본 다이얼","unverified",f"{wanted}개 요구 · 원본 구조 직접 확인 필요",result["source"])
        else:
            flag("원본 다이얼","met" if len(controls)==wanted else "unmet",
                 f"편집 원본에서 {len(controls)}개 확인 · 독립 회전은 별도 검토","design/design.json","asset/report.json")
    for feature in req.get("preserve",[]):
        flag("최종 보존 · "+feature,"unverified","외부 결과의 구조와 작동을 직접 확인하세요.",result["source"])
    for shot in req.get("captures",[]):
        key = tuple(shot[k] for k in IDENTITY)
        name = " · ".join(key)
        matches = [p for p,label in checks.get("labels",{}).items()
                   if p.lower().endswith(".png") and identity(label)==key]
        if not matches:
            reason = "조건에 맞게 표시된 촬영 증거가 없습니다."
            if camera:
                reason += f" 내장 통제광은 {camera['lens_mm']:g}mm로 촬영했습니다."
                if "lens_mm" in shot and shot["lens_mm"]!=camera["lens_mm"]:
                    reason += f" 지정한 {shot['lens_mm']:g}mm와 다릅니다."
            flag("촬영 제출 · "+name,"unmet",reason,*(["asset/report.json"] if camera else []))
        else:
            flag("촬영 제출 · "+name,"met","표시된 자료 접수와 지문만 확인",*matches)
            required = f"{shot['lens_mm']:g}mm · " if "lens_mm" in shot else ""
            flag("실제 촬영 · "+name,"unverified",required+"구도와 환경은 직접 확인하세요.",*matches)
    for text in dict.fromkeys([*order["must"],*req.get("checks",[]),order["request"]]):
        if text:
            flag(text,"unverified","미술·사용 맥락은 직접 검토하세요.","brief.md")
    items.sort(key=lambda i: ("unmet","unverified","met").index(i["status"]))
    yes,no,pending = [sum(i["status"]==s for i in items) for s in ("met","unmet","unverified")]
    return dict(summary=f"제작 완료 · 확인 항목 {len(items)}개 중 충족 {yes}, 미충족 {no}, 미검증 {pending}",
                items=items,warnings=[WARNINGS.get(w,w) for w in static.get("warnings",[])])
