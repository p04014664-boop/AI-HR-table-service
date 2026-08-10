"""拿进度表真实出现过的 (岗位, 岗位大类) 组合，过一遍归档映射，看每份面评会落到哪。

为什么要它：映射键是手写字符串，写错不报错、只是静默不归档。唯一可信的判据是用表里真实
出现过的组合跑一遍路由，看覆盖率和落点，而不是照岗位选项列表推。

验的是【当前环境变量里的真配置】(config.cfg)，不是代码里抄的副本——抄一份就会跟线上漂移，
而且真实 folder token 不该进仓库(本仓库是 public)。所以跑之前先 source 线上 .env。

用法：
    python3 check_folder_routing.py pairs.json           # 落点表 + 覆盖率
    python3 check_folder_routing.py pairs.json --names    # 额外调飞书取文件夹标题(需应用凭据)

pairs.json 格式：[["岗位","岗位大类",条数], ...]，由只读拉表脚本生成。
纯计算 + 可选的只读取标题，不建不改任何文档。
"""
import json
import sys

import mianping
from config import cfg


def _titles(tokens):
    """可选：把 folder token 换成文件夹标题，输出更好读。取不到就退回打码 token。"""
    out = {}
    try:
        import requests
        from feishu import Feishu, BASE
        fs = Feishu()
        docs = [{"doc_token": t, "doc_type": "folder"} for t in tokens if t]
        if not docs:
            return out
        r = requests.post(f"{BASE}/drive/v1/metas/batch_query", headers=fs._h(),
                          json={"request_docs": docs}, timeout=25).json()
        for m in ((r.get("data") or {}).get("metas") or []):
            out[m.get("doc_token")] = m.get("title") or ""
    except Exception as e:
        print(f"(取文件夹标题失败，改用打码 token 显示: {e})")
    return out


def _mask(tok):
    """folder token 打码：留尾 6 位够核对，又不至于把完整位置标识打印到日志/粘贴板里。"""
    return f"…{tok[-6:]}" if tok and len(tok) > 6 else (tok or "")


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    want_names = "--names" in sys.argv
    path = args[0] if args else "pairs.json"
    pairs = json.load(open(path))

    mapping = cfg.MIANPING_FOLDERS or {}
    default = cfg.MIANPING_FOLDER_DEFAULT
    if not mapping and not default:
        print("环境变量里没有 MIANPING_FOLDERS / MIANPING_FOLDER_DEFAULT：")
        print("归档处于关闭状态，全部面评仍建在秒聘应用空间。先 source 线上 .env 再跑。")
        return 1
    print(f"映射条目 {len(mapping)} 条，兜底目录 {'已配 ' + _mask(default) if default else '未配'}\n")

    names = _titles(set(list(mapping.values()) + [default])) if want_names else {}

    def label(tok):
        if not tok:
            return "(不归档·留应用空间)"
        return names.get(tok) or _mask(tok)

    rows, buckets, total, fallback = [], {}, 0, 0
    for pos, cat, n in pairs:
        tok = mianping.folder_for(cfg, pos, cat)
        name = label(tok)
        if tok and tok == default:
            name += " ★兜底"
        rows.append((n, pos, cat, name))
        buckets[name] = buckets.get(name, 0) + n
        total += n
        if tok and tok == default:
            fallback += n

    print("落点明细（按条数降序）：")
    for n, pos, cat, name in sorted(rows, key=lambda r: -r[0]):
        print(f"  {n:5d}  岗位={(pos or '(空)'):18s} 大类={(cat or '(空)'):8s} → {name}")
    print("\n各落点汇总：")
    for name, n in sorted(buckets.items(), key=lambda x: -x[1]):
        print(f"  {n:5d}  {name}")

    unarchived = sum(n for n, _, _, name in rows if name.startswith("(不归档"))
    print(f"\n总计 {total} 条 / {len(pairs)} 种组合")
    print(f"走兜底: {fallback} 条 ({fallback * 100.0 / total:.1f}%)" if total else "")
    print(f"不归档: {unarchived} 条"
          f"{'（应仅高管等显式配 - 的岗位）' if unarchived else ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
