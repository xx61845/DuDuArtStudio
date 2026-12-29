"""A game owns its profiles. Selection never crosses a project boundary."""
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from . import __version__
from .project import LIBRARY, check, identifier, local, read, save

HOME = "DuDuArtStudioProfile"
PLUGIN_OPERATIONS = {"init", "doctor", "modules", "feedback", "improve", "sync", "research", "preview", "launch"}


def boundary(root):
    return (any((root/name).exists() for name in (".git", "project.godot", "ProjectSettings/ProjectVersion.txt"))
            or any(root.glob("*.uproject")))


def discover(start):
    start = Path(start).resolve()
    check(start.is_dir(), "기존 게임 폴더를 지정하세요.")
    for root in (start, *start.parents):
        home = local(root, HOME)
        if home.exists():
            check(local(home, "project.json").is_file(), f"{home}에 project.json이 없습니다.")
            return root
        if boundary(root):
            break
    raise ValueError("게임 프로필이 없습니다. 게임 루트에서 dudu init PROJECT_ID 로 초기화하세요.")


def owned(root, name):
    """Check the nearest existing directory before creating or reading project records."""
    path = local(root, name)
    base = path if path.is_dir() else next(p for p in path.parents if p.exists())
    check(discover(base) == root, "다른 게임의 경로입니다.")
    return path


def verify_root(root, project_id):
    identifier(project_id)
    games = list(root.glob("*.uproject"))
    check(len(games) <= 1, "여러 Unreal 프로젝트가 있는 폴더입니다. 게임 루트를 분리하세요.")
    if games:
        check(local(root, games[0].name).is_file() and games[0].stem.casefold() == project_id.casefold(),
              "프로젝트 ID와 .uproject 이름을 확인하세요.")


def settings(root):
    data = read(local(root, HOME + "/project.json"))
    check(isinstance(data, dict) and set(data) == {"schema","project_id","default_profile","studio_version"}
          and type(data["schema"]) is int and data["schema"] == 1, "지원하지 않는 project.json 형식입니다.")
    verify_root(root, data["project_id"])
    if data["default_profile"] is not None:
        identifier(data["default_profile"])
    check(isinstance(data["studio_version"], str) and re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", data["studio_version"]),
          "잘못된 제작 도구 버전입니다.")
    return data


def require_version(root):
    data = settings(root)
    check(data["studio_version"] == __version__,
          f"프로젝트 버전 {data['studio_version']}과 설치된 CLI {__version__}이 다릅니다. 채택한 버전을 사용하세요.")
    return data


def readable(root):
    data=settings(root)
    check(data["studio_version"] in ("1.0.0","1.1.0","2.0.0",__version__), "지원되는 버전의 작업을 선택하세요.")
    return data


def template(name):
    base = dict(subject="장면 미지정", setup="구도와 용도를 확인한다.",
                must=["장면에 따라 달라지는 조건을 확인한다."], reject=["근거 없이 시대와 배경을 단정한다."])
    return dict(schema=1, id=name, draft=True, title=name, direction="", rights="", must=[], reject=[],
                scenes={"default":base}, radio=None, references=[], criteria={},
                departments={team:"프로젝트 방향과 이 분야의 공통 절차를 따른다."
                             for team in read(LIBRARY/"departments.json")})


def initialize(root, project_id, name, *, data=None):
    """Publish a complete new directory by rename. Never fill an existing one."""
    root = Path(root).resolve()
    check(root.is_dir() and root.parent != root, "게임 폴더를 지정하세요.")
    identifier(name)
    home = local(root, HOME)
    if project_id is not None:
        verify_root(root, project_id)
        check(not home.exists(), "이미 프로필 폴더가 있습니다. add-profile로 추가하세요.")
        if not boundary(root):
            for parent in root.parents:
                check(not (parent/HOME).exists() and not boundary(parent),
                      "게임의 하위 폴더입니다. 루트에서 초기화하세요.")
        dest = home
    else:
        require_version(root)
        dest = local(home, name)
        check(not any(p.name.casefold() == name.casefold() for p in home.iterdir()), "이미 사용 중인 프로필 이름입니다.")
    with TemporaryDirectory(dir=root, prefix=".dudu-") as tmp:
        new = Path(tmp)/"new"
        folder = new/name if project_id is not None else new
        save(folder/"profile.json", data if data is not None else template(name))
        if project_id is not None:
            save(new/"project.json", dict(schema=1, project_id=project_id, default_profile=name,
                                         studio_version=__version__))
            (new/".gitignore").write_text("/index.html\n", encoding="utf8")
        new.rename(dest)
    return local(home, name+"/profile.json")
