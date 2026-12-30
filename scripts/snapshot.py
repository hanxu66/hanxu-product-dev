"""Bind explicit local files to one review. No signing or approval is inferred."""
import argparse
import hashlib
import json
from pathlib import Path
import sys


def fingerprint(path):
    p = Path(path).expanduser()
    if p.is_symlink() or not p.is_file():
        raise ValueError("需要独立普通文件，无法核对 " + str(p))
    p = p.resolve(strict=True)
    before = p.stat()
    digest = hashlib.sha256()
    with p.open('rb') as f:
        for piece in iter(lambda: f.read(1048576), b''):
            digest.update(piece)
    after = p.stat()
    if (before.st_ino, before.st_size, before.st_mtime_ns) != (after.st_ino, after.st_size, after.st_mtime_ns):
        raise ValueError("读取期间文件改变 " + str(p))
    return {"path": str(p), "sha256": digest.hexdigest()}


def verify(m):
    if not isinstance(m, dict) or set(m) != {'schema','standard','candidate','basis','build'} or m['schema'] != 1:
        raise ValueError("清单结构错误")
    for k in ('standard','candidate'):
        if not isinstance(m[k], str) or not m[k].strip():
            raise ValueError("缺版本 " + k)
    seen = set()
    for group in ('basis','build'):
        if not isinstance(m[group],list) or not m[group]:
            raise ValueError("缺文件 " + group)
        for item in m[group]:
            if not isinstance(item,dict) or not isinstance(item.get('path'),str):
                raise ValueError("条目错误")
            p = item['path']
            if not Path(p).is_absolute() or p in seen:
                raise ValueError("文件重复或非绝对路径 " + p)
            seen.add(p)
            if fingerprint(p) != item:
                raise ValueError("文件与清单不一致 " + p)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='mode',required=True)
    for action in ['create','check']:
        sub = commands.add_parser(action)
        sub.add_argument('manifest',type=Path)
        if action == 'create':
            for key in ['standard','candidate']:
                sub.add_argument('--'+key, required=True)
            for key in ['basis','build']:
                sub.add_argument('--'+key, required=True,nargs='+')
    args = parser.parse_args()
    path = args.manifest
    if args.mode == 'create':
        data = dict(schema=1,standard=args.standard,candidate=args.candidate,
                    basis=list(map(fingerprint,args.basis)),build=list(map(fingerprint,args.build)))
        verify(data)
        with path.open('x', encoding='utf-8') as f:
            json.dump(data,f,ensure_ascii=False,indent=2)
    else:
        if not path.is_file() or path.is_symlink():
            raise ValueError("清单不可读")
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        verify(data)
    print(data['standard'],data['candidate'],"所列文件一致。未判断授权、实际启动版本或验收结果。")
    print("清单 SHA256",fingerprint(path)['sha256'])


if __name__ == '__main__':
    try:
        main()
    except (ValueError,OSError,TypeError) as e:
        sys.exit("无法确认同版 " + str(e))

