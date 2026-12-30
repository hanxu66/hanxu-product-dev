"""Check a local review against the agreed test list. Never runs a project or opens a chat."""
import argparse
import json
import os
from pathlib import Path
from snapshot import fingerprint, verify


def need(ok, message):
    if not ok:
        raise ValueError(message)


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def evaluate(folder):
    job = load(folder / "job.json")
    need(not job.get("focus"), "局部验收不能放行整体")
    ticket = load(folder / "thread.json")
    key, build = job["key"], job["build"]
    who = os.environ.get("CODEX_THREAD_ID")
    need(key == folder.name and ticket["key"] == key and who and
         who == ticket["reviewer"] and who != job["developer"], "请由本轮独立验收对话执行")
    for k in ("manifest", "brief", "selftest"):
        need(fingerprint(job[k]["path"]) == job[k], "交接材料变化")
    manifest = load(Path(job["manifest"]["path"]))
    verify(manifest)
    need(build == manifest["candidate"], "版本不符")
    return check_files(folder, key, build, load(Path(job["brief"]["path"])))


def files_only(folder):
    """For hosts without a trusted thread ID. Never issue machine receipts."""
    manifest = load(folder / "manifest.json")
    verify(manifest)
    plan = load(folder / "brief.json")
    need(plan["key"] == folder.name, "交接单不属于本轮")
    result = check_files(folder, folder.name, manifest["candidate"], plan)
    return dict(key=result["key"], build=result["build"],
                report=result["report"], cases=result["cases"], evidence=result["evidence"],
                manifest=fingerprint(folder / "manifest.json"), brief=fingerprint(folder / "brief.json"),
                identity_verified=False, files_consistent=True)


def check_files(folder, key, build, plan):
    required = plan["required"]
    need(plan["build"] == build and plan["scope"] == "full" and
         isinstance(required, list) and required and
         all(isinstance(i, str) and i.strip() for i in required)
         and len(set(required)) == len(required), "须有同版完整且无重复的必测清单")
    source = folder / "cases.json"
    rows = load(source)
    need(rows["key"] == key and rows["build"] == build, "提交的测试记录不属于本轮")
    cases = rows["cases"]
    need(isinstance(cases, list) and len(cases) == len(required)
         and {c["id"] for c in cases} == set(required), "必测范围缺失、重复或有变化")
    need(rows["open_blockers"] == [] and rows["ready"] is True, "存在阻塞或验收方未确认")
    proof = []
    for case in cases:
        need(case["status"] == "passed" and isinstance(case["actual"], str)
             and case["actual"].strip(), "未通过或无实测结果")
        path = folder / case["evidence"]
        need(not Path(case["evidence"]).is_absolute() and not path.is_symlink()
             and path.resolve().is_relative_to(folder / "proof") and path.is_file()
             and path.stat().st_size, "证据必须是本轮 proof 内非空的普通文件")
        proof.append(fingerprint(path))
    report = folder / "report.md"
    text = report.read_text(encoding="utf-8-sig")
    header = text.partition("\n")[0].strip()
    need(header == f"{key} {build}", "报告首行须为本轮标识、单个空格、构建号")
    return dict(key=key, build=build, gate="passed", product_accepted=True,
                report=fingerprint(report), cases=fingerprint(source), evidence=proof)


def verify_pass(folder, job, files):
    """Read back the same round before submission and acknowledgement."""
    report, machine, gate = [folder / n for n in ("report.md", "machine.json", "gate.json")]
    need(files == list(map(fingerprint, (report, machine, gate))), "提交的报告或检查文件与本轮不符")
    need(load(gate) == dict(key=job["key"], build=job["build"], gate="passed",
                            product_accepted=True, machine=files[1]), "门禁不属于本轮")
    expected = check_files(folder, job["key"], job["build"], load(Path(job["brief"]["path"])))
    need(expected == load(machine), "报告、用例或原始证据已变化")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--files-only", action="store_true", help="仅核对证据，不签发验收或身份凭据")
    parser.add_argument("--compare", type=Path, help="与验收方发回的文件摘要清单比较，仅与 --files-only 一起用")
    args = parser.parse_args()
    if args.compare and not args.files_only:
        parser.error("--compare requires --files-only")
    root = args.folder.resolve()
    try:
        if args.files_only:
            summary = files_only(root)
            if args.compare:
                need(summary == load(args.compare), "与验收方发回的清单、报告或证据不一致")
            print(json.dumps(summary, ensure_ascii=True))
            raise SystemExit(0)
        machine = root / "machine.json"
        gate = root / "gate.json"
        data = evaluate(root)
        def store(path, value):
            if path.exists():
                need(not path.is_symlink() and load(path) == value, "已登记的证据有变化")
            else:
                with path.open("x", encoding="utf-8") as output:
                    json.dump(value, output, ensure_ascii=False, indent=2)
        store(machine, data)
        store(gate, dict(key=data["key"], build=data["build"], gate="passed",
                         product_accepted=True, machine=fingerprint(machine)))
        print("必测编号、证据与本轮版本一致。结果质量仍由独立验收方负责。")
    except (ValueError, KeyError, TypeError, OSError, AttributeError) as error:
        raise SystemExit("未生成有效通过结论 " + str(error))
