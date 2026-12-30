"""Durable handoff for the project. The host performs thread operations."""
import argparse
from platform_io import exclusive_lock, publish_once
import re
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path
from snapshot import fingerprint, verify


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def once(path, data):
    """Publish one complete record. A lost response must not issue a second operation."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    try:
        try:
            publish_once(f.name, path)
            return True
        except FileExistsError:
            require(read(path) == data, "已有不同记录，核对原轮次")
            return False
    finally:
        Path(f.name).unlink(missing_ok=True)


def asset(path):
    require(Path(path).stat().st_size, "证据为空")
    return fingerprint(path)


def current(job):
    for key in ("manifest", "selftest", "brief"):
        item = job[key]
        require(asset(item["path"]) == item, key + " 发生变化")
    manifest = read(Path(job["manifest"]["path"]))
    require(job["build"] == manifest["candidate"], "构建与清单不符")
    verify(manifest)
    for item in job.get("focus_evidence", []):
        require(asset(item["path"]) == item, "局部自测原件变化")


def identity(project, build, request=None, focus=None):
    parts = [project, build] + ([request] if request else [])
    if focus:
        parts.append({"focus":focus})
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()[:24]


def job_at(folder):
    item = read(folder / "job.json")
    require(folder.name == item["key"] == identity(item["project"], item["build"], item.get("new_request"), item.get("focus")), "轮次与项目或构建不一致")
    return item


def reviewer_at(folder, job):
    ref = read(folder / "thread.json")
    require(isinstance(ref, dict) and ref.get("key") == job["key"] and ref.get("reviewer") and ref["reviewer"] != job["developer"],
            "验收对话绑定来自不同轮次或与开发重合")
    if job.get("reuse"):
        require(ref["reviewer"] == job["reuse"], "同主版本必须使用已登记的验收对话")
    require(ref["reviewer"] not in job.get("excluded", []), "非本项目本主版本的独立验收对话")
    return ref["reviewer"]


def history(root, job):
    reviewers, seen = set(), {job["key"]}
    item = job
    while item["previous"]:
        key = item["previous"]
        require(isinstance(key, str) and len(key) == 24 and
                all(c in "0123456789abcdef" for c in key) and key not in seen, "错误的前序轮次")
        seen.add(key)
        folder = root / key
        item = job_at(folder)
        require(item["project"] == job["project"] and item["developer"] == job["developer"],
                "复验必须由原项目的开发对话发起")
        reviewer = reviewer_at(folder, item)

        reviewers.add(reviewer)
        require(read(folder / "ack.json") == dict(key=key, developer=item["developer"],
                result=asset(folder / "result.json")), "缺少对应轮次的原开发收据")
        require(get_result(folder, item)["outcome"] in ("failed","blocked"), "前轮不是有效失败或受阻")
    return reviewers


def verify_round_files(folder, job, files):
    if not job.get("reuse"):
        return
    require(files and all(Path(x["path"]).is_relative_to(folder) for x in files),
            "沿用对话时须在本轮独立目录交卷，不能直接引用旧附件")
    for record in folder.parent.glob("*/result.json"):
        if record.parent == folder or not re.fullmatch("[0-9a-f]{24}", record.parent.name):
            continue
        prior = job_at(record.parent)
        if prior["project"] != job["project"] or prior.get("sequence", 0) >= job["sequence"]:
            continue
        old = read(record)
        if old.get("files"):
            require(files[0]["sha256"] != old["files"][0]["sha256"],
                    "报告与旧轮完全相同，请按本轮版本重新取证并标注轮次")


def get_result(folder, job):
    result = read(folder / "result.json")
    require(isinstance(result, dict) and result.get("key") == job["key"] and result.get("reviewer") == reviewer_at(folder, job),
            "结论对象错误")
    verify_round_files(folder, job, result["files"])
    for file in result["files"]:
        require(asset(file["path"]) == file, "结果文件变化")
    if result["outcome"] == "passed":
        from check_review import verify_pass
        verify_pass(folder, job, result["files"])
    return result


def major(build, explicit=None):
    # Project-defined labels take precedence. Never mistake a timestamp for a release.
    token = (explicit or build).strip()
    match = re.fullmatch(r"[vV]?(\d{1,5})(?:\.\d+)*(?:[-+][0-9A-Za-z.+_-]+)?", token)
    if match:
        return str(int(match.group(1)))
    if explicit:
        require(bool(token), "缺主版本")
        return token
    return None


def reserve(root, folder, job, a):
    root.mkdir(parents=True, exist_ok=True)
    with exclusive_lock(root / ".handoff.lock"):
        label = major(job["build"], getattr(a, "major", None))
        initial = getattr(a, "existing_reviewer", None)
        if (folder / "job.json").exists():
            saved = job_at(folder)
            require(all(saved.get(k) == val for k,val in job.items()), "已有不同记录，核对原轮次")
            require(not label or saved.get("major", label) == label, "已有主版本不符")
            return dict(next="resume", folder=str(folder), **saved)
        records = []
        for file in root.glob("*/job.json"):
            if not re.fullmatch("[0-9a-f]{24}", file.parent.name):
                continue
            prior = job_at(file.parent)
            if prior["project"] != job["project"]:
                continue
            require((file.parent / "ack.json").is_file(), "本项目有未核收轮次，先恢复 " + prior["key"])
            if not job.get("focus") and prior.get("focus"):
                # A reviewer artifact is not developer self-test evidence, even if renamed.
                result = read(file.parent / "result.json")
                restricted = [prior["selftest"], *result["files"]]
                restricted.extend(asset(file.parent / name) for name in
                                  ("job.json","thread.json","result.json","ack.json"))
                require(all(job["selftest"]["sha256"] != x["sha256"] and
                            job["selftest"]["path"] != x["path"] for x in restricted),
                        "局部交接或报告不能用作完整自测凭据")
            review = reviewer_at(file.parent, prior)
            require(read(file.parent / "ack.json") == dict(key=prior["key"], developer=prior["developer"],
                    result=asset(file.parent / "result.json")), "旧轮次收据不符")
            records.append((prior.get("sequence", 0), file.stat().st_mtime_ns, prior, review))
        records.sort(key=lambda row:row[:2])
        developers = {row[2]["developer"] for row in records} | {job["developer"]}
        reviewers = {row[3] for row in records}
        require(not reviewers.intersection(developers), "开发与验收身份不能交叉")
        if not label:
            require(not records or records[-1][2].get("major") in (None,"unversioned") and
                    not major(records[-1][2]["build"]), "构建号不含主版本，请从项目读取并传 --major")
            label = "unversioned"
        same = [row for row in records if (row[2].get("major") or major(row[2]["build"]) or "unversioned") == label]
        require(not initial or (not same and not job.get("new_request") and
                initial not in reviewers | developers), "既有验收对话登记冲突")
        reuse = None
        if not job.get("new_request"):
            reuse = same[-1][3] if same else initial
        job.update(major=label, sequence=(records[-1][0] if records else 0)+1,
                   reuse=reuse, excluded=sorted((reviewers | developers) - {reuse}))
        once(folder / "job.json", job)
        return dict(next="reuse_thread" if reuse else "create_thread", folder=str(folder), **job)


def run(a, me):
    require(me, "缺少当前对话 ID")
    root = a.folder.resolve()
    if a.action == "prepare":
        m = read(a.manifest)
        require(a.stage in ("development", "repair") and a.selftest_passed and not a.stop,
                "未满足正式候选、自测通过及继续条件")
        require(bool(a.project.strip()), "缺项目名")
        request = getattr(a, "new_thread_request", None)
        require(request is None or request.strip(), "新建对话须有本人明确要求的来源")
        ids = getattr(a, "focus", None)
        if ids is not None:
            require(ids and all(isinstance(i,str) and i.strip() and i.strip()==i for i in ids), "局部编号无效")
        focus = sorted(set(ids or []))
        key = identity(a.project, m["candidate"], request, focus)
        directory = root / key
        job = dict(project=a.project, build=m["candidate"], key=key, developer=me,
                   manifest=asset(a.manifest), brief=asset(a.brief), selftest=asset(a.selftest),
                   previous=a.previous, stage=a.stage)
        if focus:
            proof = read(a.selftest)
            require(proof.get("candidate")==job["build"] and isinstance(proof.get("passed"),list)
                    and sorted(proof["passed"])==focus, "自测范围或构建不匹配")
            require(isinstance(proof.get("remaining"),list) and proof["remaining"] and
                    all(isinstance(x,str) and x.strip() and x not in focus for x in proof["remaining"]),
                    "请分清剩余范围，全部就绪改送整验")
            evidence = proof.get("evidence")
            require(isinstance(evidence,list) and evidence and
                    all(Path(x).is_absolute() and Path(x).is_file() for x in evidence), "缺局部自测原件")
            job.update(focus=focus, focus_evidence=[asset(x) for x in evidence])
        else:
            try:
                proof = read(a.selftest)
            except (ValueError, UnicodeError):
                proof = None
            if isinstance(proof,dict):
                require(not (proof.get("remaining") or proof.get("focus") or
                             proof.get("scope") in ("focused","partial") or
                             proof.get("outcome") in ("focused","failed","blocked") or
                             proof.get("product_accepted") is False or
                             proof.get("candidate",job["build"]) != job["build"]),
                        "局部、未通过或不同构建的凭据不可用于整验")
        if request:
            job["new_request"] = request
        current(job)
        if a.previous:
            require(a.stage == "repair", "关联复验必须是修复轮次")
            history(root, job)
        return reserve(root, directory, job, a)

    job = job_at(root)
    key = job["key"]
    owner = me == job["developer"]
    prior = history(root.parent, job)
    if a.action == "bind":
        expected = job.get("reuse")
        require(a.reviewer == expected if expected else a.reviewer not in prior, "对话不符合本轮主版本与独立性要求")
        require(a.reviewer not in job.get("excluded", []), "该对话不能用于本轮验收")
        require(owner and a.reviewer and me != a.reviewer, "验收对话必须独立，由发起方绑定")
        once(root / "thread.json", dict(key=key, reviewer=a.reviewer))
    if not (root / "thread.json").exists():
        require(owner and a.action == "status", "等待开发对话绑定")
        return dict(next="bind_existing" if job.get("reuse") else "locate_thread", **job)
    reviewer = reviewer_at(root, job)
    require(reviewer == job.get("reuse") or reviewer not in prior, "本轮不是同主版本续接")
    require(owner or me == reviewer, "对话不匹配")
    if a.action == "finish":
        require(me == reviewer and not owner, "仅绑定的独立验收对话可交卷")
        require(not job.get("focus") or a.outcome != "passed", "局部结果不能放行整体")
        if a.outcome != "blocked":
            current(job)
        files = [asset(a.report)]
        if a.machine:
            files.append(asset(a.machine))
        if a.gate:
            files.append(asset(a.gate))
        verify_round_files(root, job, files)
        if a.outcome == "passed":
            require(a.machine and a.gate, "缺完整验收报告或门禁")
            require(len({f["path"] for f in files}) == 3, "报告、机器结果和门禁应独立留存")
            for p in (a.machine, a.gate):
                data = read(p)
                require(data.get("gate") == "passed" and data.get("product_accepted") is True,
                        "门禁未放行")
        if a.outcome == "passed":
            from check_review import verify_pass
            verify_pass(root, job, files)
        once(root / "result.json", dict(key=key, reviewer=me, outcome=a.outcome, files=files))
    info = dict(**job, reviewer=reviewer)
    if not (root / "result.json").exists():
        require(a.action != "ack", "验收尚未交卷")
        current(job)
        return dict(next="wait" if owner else "review", **info)
    result = get_result(root, job)
    ack = dict(key=key, developer=job["developer"], result=asset(root / "result.json"))
    try:
        current(job)
        info["same_candidate"] = True
    except (ValueError, OSError, TypeError, KeyError):
        info["same_candidate"] = False
    if a.action == "ack":
        require(owner and a.reviewer == reviewer and a.build == job["build"], "原开发对话、验收对话或构建不符")
        once(root / "ack.json", ack)
    if (root / "ack.json").exists():
        require(read(root / "ack.json") == ack, "收件记录不符")
        return dict(next="received", result=result, **info)
    return dict(next="read_and_ack" if owner else "return_to_developer", result=result, **info)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    subs = cli.add_subparsers(dest="action", required=True)
    for action in ("prepare", "bind", "status", "finish", "ack"):
        p = subs.add_parser(action)
        p.add_argument("folder", type=Path)
        if action == "prepare":
            p.add_argument("--project", required=True)
            p.add_argument("--stage", choices=["development","repair","prototype","test","query"], required=True)
            for name in ("manifest","brief","selftest"):
                p.add_argument("--"+name, type=Path, required=True)
            p.add_argument("--selftest-passed",action="store_true")
            p.add_argument("--focus", action="append", help="已通过自测的局部编号，可多次指定。整验省略")
            p.add_argument("--stop",action="store_true")
            p.add_argument("--previous")
            p.add_argument("--major", help="项目确认的主版本，构建名不含版本时请显式传入")
            p.add_argument("--existing-reviewer", help="首次接入时已核实的本项目同主版本验收对话 ID")
            p.add_argument("--new-thread-request", help="仅本人明确要求另开时传入该次请求唯一引用")
        if action in ("bind","ack"):
            p.add_argument("--reviewer", required=True)
        if action == "ack":
            p.add_argument("--build", required=True)
        if action == "finish":
            p.add_argument("--outcome", choices=["passed","failed","blocked","focused"],required=True)
            p.add_argument("--report", type=Path,required=True)
            p.add_argument("--machine", type=Path)
            p.add_argument("--gate", type=Path)
    try:
        print(json.dumps(run(cli.parse_args(),os.environ.get("CODEX_THREAD_ID")), ensure_ascii=True))
    except (ValueError, KeyError, OSError, TypeError, AttributeError) as e:
        sys.exit("交接未推进 " + str(e))
