"""面评归档到岗位文件夹 · 真实链路验收脚本。

为什么要它：归档能否成功完全取决于飞书那边的两个前提——目标文件夹把「句子秒聘」
加为协作者（可编辑），以及应用有 drive:drive / space:document:move 权限。这两件事在
代码里看不出来，只能真调一次接口才算数。

用法（在配好 .env 的机器/容器里跑）：
    python3 verify_mianping_folder.py                 # 只读预检：映射是否可解析、文件夹是否可达
    python3 verify_mianping_folder.py --apply         # 真建一篇测试文档 → 回读确认 → 删除
    python3 verify_mianping_folder.py --apply --keep  # 同上但保留测试文档，便于人工在界面确认

只读预检不产生任何写操作。--apply 会建/删一篇标题带 [归档验收] 的测试文档，不碰任何候选人。
"""
import argparse
import sys

import requests

import mianping
from config import cfg
from feishu import Feishu, BASE

TEST_TITLE = "[归档验收] 秒聘面评归档测试-可删除"


def _skip(tok):
    """映射值 '-'/'none' 是「显式不归档」的记法，不是文件夹 token，别拿去查可达性。"""
    return str(tok or "").strip().lower() in ("-", "none")


def _mask(tok):
    """folder token 打码：留尾 6 位够核对落点，又不至于把完整位置标识打进日志/截图。"""
    return f"…{tok[-6:]}" if tok and len(tok) > 6 else (tok or "")


def _folders():
    """待验收的 (标签, folder_token) 列表：配置里的全部映射 + 默认目录，去重。

    显式不归档的项(值为 '-')要排除：否则高管那几个岗位会被当成 token 去查，
    必然报「文件夹不可达」，线上一配就是 3 个假失败。
    """
    out, seen = [], set()
    for key, tok in (cfg.MIANPING_FOLDERS or {}).items():
        if _skip(tok):
            continue   # 上面映射清单已标「(显式不归档)」，这里不必再刷一遍
        if tok not in seen:
            seen.add(tok)
            out.append((key, tok))
    if cfg.MIANPING_FOLDER_DEFAULT and cfg.MIANPING_FOLDER_DEFAULT not in seen:
        out.append(("(默认目录)", cfg.MIANPING_FOLDER_DEFAULT))
    return out


def _folder_reachable(fs, token):
    """应用身份能否看到这个文件夹（看不到 → 八成没把秒聘加成协作者）。"""
    r = requests.post(
        f"{BASE}/drive/v1/metas/batch_query", headers=fs._h(),
        json={"request_docs": [{"doc_token": token, "doc_type": "folder"}]}, timeout=20,
    ).json()
    if r.get("code") != 0:
        return False, f"{r.get('code')} {r.get('msg')}"
    metas = (r.get("data") or {}).get("metas") or []
    if not metas:
        failed = (r.get("data") or {}).get("failed_list") or []
        return False, f"应用看不到该文件夹 {failed or ''}"
    return True, metas[0].get("title", "")


def _in_folder(fs, folder_token, doc_token):
    """回读：文档是否真的在目标文件夹里。拿不到列表权限时返回 None（未能证实，不算通过）。

    必须翻页：岗位文件夹动辄两三百份历史面评，只取一页会把「已归档」误判成「没归档」。
    """
    seen, page = 0, None
    while True:
        params = {"folder_token": folder_token, "page_size": 200}
        if page:
            params["page_token"] = page
        r = requests.get(f"{BASE}/drive/v1/files", headers=fs._h(),
                         params=params, timeout=30).json()
        if r.get("code") != 0:
            return None, f"{r.get('code')} {r.get('msg')}"
        data = r.get("data") or {}
        files = data.get("files") or []
        seen += len(files)
        if any(f.get("token") == doc_token for f in files):
            return True, f"共扫 {seen} 项"
        page = data.get("next_page_token")
        if not data.get("has_more") or not page:
            return False, f"共扫 {seen} 项"


def _trash(fs, doc_token):
    r = requests.delete(f"{BASE}/drive/v1/files/{doc_token}", headers=fs._h(),
                        params={"type": "docx"}, timeout=30).json()
    return r.get("code") == 0, f"{r.get('code')} {r.get('msg')}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="真建测试文档并移入（默认只做只读预检）")
    ap.add_argument("--keep", action="store_true", help="保留测试文档，不删除")
    args = ap.parse_args()

    print("== 归档映射（具体岗位优先 → 岗位大类 → 默认目录）==")
    if not cfg.MIANPING_FOLDERS and not cfg.MIANPING_FOLDER_DEFAULT:
        print("  未配置 MIANPING_FOLDERS / MIANPING_FOLDER_DEFAULT：归档关闭，面评仍建在应用空间。")
        return 0
    for key, tok in (cfg.MIANPING_FOLDERS or {}).items():
        print(f"  {key} → {'(显式不归档)' if _skip(tok) else _mask(tok)}")
    if cfg.MIANPING_FOLDER_DEFAULT:
        print(f"  (默认目录) → {_mask(cfg.MIANPING_FOLDER_DEFAULT)}")

    # 抽样核对解析优先级，确认线上配置真按预期落点。
    # 大类必须写进度表里的真值(「研发团队」而不是「研发」)，否则这里会显示「不归档」，
    # 把正常的配置误报成坏的——键写错正是这个功能最容易犯的错，样例本身不能先犯。
    for pos, cat in (("后端工程师", "研发团队"), ("HR", "职能团队"),
                     ("财务专员", "职能团队"), ("COO", "商业化团队")):
        got = mianping.folder_for(cfg, pos, cat)
        print(f"  解析 岗位={pos} 大类={cat} → {_mask(got) if got else '(不归档·留应用空间)'}")

    fs = Feishu()
    try:      # 没有应用凭据时给一句人话，别甩 traceback：这脚本本来就是给人跑来看结论的
        fs.token()
    except Exception as e:
        print(f"\n取应用 token 失败，后面的真实链路检查跑不了：{e}")
        print("→ 这台机器没有 FEISHU_APP_ID/SECRET。请在生产容器里跑，或先 source 线上 .env。")
        return 1

    bad = 0
    for label, tok in _folders():
        ok, info = _folder_reachable(fs, tok)
        print(f"\n== {label} {_mask(tok)} ==")
        print(f"  文件夹可达: {'OK' if ok else 'FAIL'} {info}")
        if not ok:
            print("  → 让文件夹 owner 把「句子秒聘」加为协作者（可编辑），并确认应用有 move 权限。")
            bad += 1
            continue
        if not args.apply:
            continue

        did = None
        try:
            did, url = fs.create_doc(TEST_TITLE, [], folder_token=tok)
            print(f"  测试文档: {url}")
            inside, err = _in_folder(fs, tok, did)
            if inside is True:
                print("  归档回读: OK 文档已在目标文件夹内")
            elif inside is False:
                print("  归档回读: FAIL 文档不在该文件夹（move 被拒或未生效）")
                bad += 1
            else:
                print(f"  归档回读: 未能证实（缺列举权限：{err}），请在飞书界面人工确认")
                bad += 1
        except Exception as e:
            print(f"  测试文档创建失败: {e}")
            bad += 1
        finally:
            if did and not args.keep:
                ok2, msg = _trash(fs, did)
                print(f"  清理测试文档: {'OK' if ok2 else 'FAIL ' + msg}")

    print(f"\n结论: {'全部通过' if bad == 0 else f'{bad} 项需要处理'}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
