"""WorkBuddy local helpers. No host settings, credentials, network or cleanup."""
import argparse
import json
import os
from pathlib import Path
import tempfile


def workspace(parent):
    """Allocate per attempt, even when an old attempt crashed."""
    evidence = Path(parent).resolve(strict=True)
    if not evidence.is_dir():
        raise ValueError("需要已建好的本轮证据目录")
    temp = Path(tempfile.gettempdir()).resolve()
    if temp == evidence or evidence in temp.parents:
        raise ValueError("系统临时目录不能位于证据目录内")
    session = Path(tempfile.mkdtemp(prefix="product-test-", dir=str(temp)))
    attempt = evidence / session.name
    attempt.mkdir(exist_ok=False)
    profile = session / "profile"
    profile.mkdir()
    downloads = attempt / "downloads"
    downloads.mkdir()
    return dict(profile=str(profile), downloads=str(downloads), attempt=str(attempt))


def local_folder(raw):
    p = Path(raw)
    if p.is_absolute() or p.drive or ".." in p.parts:
        raise ValueError("使用项目内的相对路径")
    root = Path.cwd().resolve()
    real = p.resolve(strict=True)
    if root not in real.parents or not real.is_dir() or real != root / p:
        raise ValueError("仅限项目内真实轮次目录")
    return p


def manual(folder, action):
    base = local_folder(folder)
    plan = base / "交接单.md"
    report = base / "report.md"
    legacy = base / "报告.md"
    if action == "send":
        results = (report, legacy, base / "收件记录.md", base / "returned.json", base / "cases.json")
        proof = base / "proof"
        if os.path.lexists(proof) and (proof.is_symlink() or not proof.is_dir() or any(proof.iterdir())):
            raise ValueError("已有验收痕迹，请先查原任务状态，不重复派发")
        if any(os.path.lexists(path) for path in results):
            raise ValueError("已有结果，先核对本轮进度，不重复派发")
    elif os.path.lexists(legacy):
        if os.path.lexists(report):
            raise ValueError("本轮有两份报告，请先核对真实版本和证据")
        report = legacy
    source = plan if action == "send" else report
    if source.is_symlink() or not source.is_file() or not source.stat().st_size:
        raise ValueError(f"请检查本轮文件 {source}")
    if action == "send":
        return f"请用本项目的 hanxu-product-dev 独立验收「{plan.as_posix()}」，只测不改，结论写到「{report.as_posix()}」，完成后给我核收原话。"
    return f"请用本项目的 hanxu-product-dev 核收「{report.as_posix()}」，对照交接单、版本及证据，记录结论和遗留问题，先不改、不发布。"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("workspace", "send", "return"))
    parser.add_argument("directory")
    args = parser.parse_args()
    try:
        if args.action == "workspace":
            print(json.dumps(workspace(args.directory)))
        else:
            print(manual(args.directory, args.action))
    except (ValueError, OSError) as e:
        parser.error(str(e))


if __name__ == "__main__":
    main()
