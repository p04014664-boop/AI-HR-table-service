"""核心两条规则 + 手动传简历。全部用应用身份，DRY_RUN 安全演练。"""
import os
import json
import logging
import re
import time as _t
import requests
from config import cfg
from feishu import Feishu
import doubao
import resume
import mianping
import standards

log = logging.getLogger("rules")
fs = Feishu()


def _cell(v):
    if isinstance(v, list):
        return " ".join((x.get("text") or x.get("name", "")) if isinstance(x, dict) else str(x) for x in v)
    if isinstance(v, dict):
        return v.get("text") or v.get("link") or ""
    return v if isinstance(v, str) else ""


_EXPERIENCE_SUFFIX_RE = re.compile(
    r"^(?P<name>[\u3400-\u9fff·]{2,8})\s+"
    r"(?:\d+(?:\.\d+)?(?:[-~～—至]\d+(?:\.\d+)?)?年(?:以上)?(?:经验)?|"
    r"经验不限|应届(?:生)?)$"
)


def _candidate_name(value):
    """去掉 AI-HR/BOSS 偶尔拼进姓名末尾的工作年限；其余姓名原样保留。

    只接受「2-8 个中文姓名字符 + 空格 + 明确年限」这一种窄格式，
    不做模糊截断，避免把真实姓名或相近候选人误归并。
    """
    name = _cell(value).strip()
    match = _EXPERIENCE_SUFFIX_RE.fullmatch(name)
    return match.group("name") if match else name


def _doc_link(v):
    """飞书链接字段 → 可解析的文档链接；优先 link/token，避免只拿到展示文本。"""
    rows = v if isinstance(v, list) else [v]
    for row in rows:
        if isinstance(row, dict):
            if row.get("link"):
                return row["link"].strip()
            if row.get("token"):
                return f"https://juzihudong.feishu.cn/docx/{row['token']}"
            match = _RE_DOC.search(row.get("text", ""))
            if match:
                return f"https://juzihudong.feishu.cn/docx/{match.group(1)}"
        elif isinstance(row, str):
            match = _RE_DOC.search(row)
            if match:
                return f"https://juzihudong.feishu.cn/docx/{match.group(1)}"
    return ""


def _rich_record_doc_link(rid, field_name):
    """按单条记录读取富文本数组，保留飞书文档卡片里的原始 link/token。"""
    try:
        record = fs.get_record(
            cfg.PROG_APP,
            cfg.PROG_TABLE,
            rid,
            text_field_as_array=True,
        )
        return _doc_link((record or {}).get("fields", {}).get(field_name))
    except Exception as e:
        log.warning(f"读取{field_name}原始链接失败({rid}): {e}")
        return ""


def _resolve_transcript_doc_url(rid, value, state, modified_time=None):
    """逐字稿文本字段转文档卡片后，通过富文本数组恢复原始 URL。"""
    modified = str(modified_time or "")
    cached = state.get("transcript_docs", {}).get(rid, "")
    if (
        cached
        and modified
        and state.get("transcript_doc_modified", {}).get(rid) == modified
    ):
        return cached
    url = _doc_link(value)
    if not url and _cell(value).strip():
        url = _rich_record_doc_link(rid, "逐字稿链接")
    if url:
        state.setdefault("transcript_docs", {})[rid] = url
        if modified:
            state.setdefault("transcript_doc_modified", {})[rid] = modified
        return url
    return cached


def _canonical_transcript_link(link):
    """同一飞书文档的分享参数不同，也必须视为同一份逐字稿。"""
    match = _RE_DOC.search((link or "").strip())
    if match:
        return f"https://juzihudong.feishu.cn/docx/{match.group(1)}"
    return (link or "").strip()


def _eval_marker_matches(marker, link):
    marker = marker or ""
    if marker.startswith("BAD:"):
        return marker == f"BAD:{link}"
    return _canonical_transcript_link(marker) == _canonical_transcript_link(link)


def _people(v):
    """人员字段 → (open_id列表, 姓名列表)。姓名只取表格字段，不从逐字稿猜。"""
    rows = v if isinstance(v, list) else []
    ids = [x.get("id") for x in rows if isinstance(x, dict) and x.get("id")]
    names = [x.get("name") for x in rows if isinstance(x, dict) and x.get("name")]
    return ids, names


def _load_state():
    if os.path.exists(cfg.STATE_FILE):
        try:
            return json.load(open(cfg.STATE_FILE))
        except Exception:
            pass
    return {"synced": [], "reached": []}


def _write_state(s):
    """原子落盘(tmp+replace)。调用方须持有 _sync_lock。"""
    os.makedirs(os.path.dirname(cfg.STATE_FILE) or ".", exist_ok=True)
    tmp = cfg.STATE_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(s, f, ensure_ascii=False)
    os.replace(tmp, cfg.STATE_FILE)


def _save_state(s):
    """主循环规则存整个 state → 收口到 _sync_lock,并在锁内重读磁盘最新 synced 覆回。
    防止主循环用陈旧 synced 清掉 webhook 线程(_finish)刚落盘的白名单 → 候选人重复建档
    (=187 bug 换姿势偶发复发,宏佳 review 指出)。synced 只由 _finish 在锁内独占写;
    其余 key(reached/handover/round_invited…)只有主循环单线程写,不冲突。"""
    with _sync_lock:
        try:
            s["synced"] = _load_state().get("synced", s.get("synced", []))
        except Exception:
            pass
        _write_state(s)


def _enrich_candidate(rid, name, f, opts, phone_written):
    """后台补全(不阻塞秒建——玄玄最高优先级:记录先出现,解析动作滞后补):
    ①豆包判岗位(~9s)→回填 岗位/大类；渠道固定为 AI-HR ②解析简历补身份/手机 ③搬简历附件
    ④统一由秒聘新建正式面评，AI-HR原面评只保留为来源链接。"""
    positions, categories, channels, screen = opts
    mp_raw = f.get("面评")
    source_eval_url = (mp_raw[0].get("link")
                       if isinstance(mp_raw, list) and mp_raw and isinstance(mp_raw[0], dict)
                       else "")
    # ① 岗位判定(豆包慢动作,之前卡在建档主路径导致进表要10秒;挪到这里,记录已先出现)
    patch = {}
    try:
        boss = _cell(f.get("岗位"))
        src = _cell(f.get("简历来源"))
        j = doubao.classify_position(boss, src, positions, categories, channels)
        if j.get("岗位") in positions:
            patch["岗位"] = j["岗位"]
        if j.get("大类") in categories:
            patch["岗位大类"] = j["大类"]
        # AI-HR 是候选人进入招聘进度表的真实入口，不能被简历来源或模型判断覆盖。
        patch["渠道"] = "AI-HR"
        if patch and not cfg.DRY_RUN:
            fs.update_record(cfg.PROG_APP, cfg.PROG_TABLE, rid, patch)
        log.info(f"  ✅ 岗位后台回填: {name} 岗位={patch.get('岗位', '?')}")
    except Exception as e:
        log.warning(f"  {name} 岗位判定后台补全失败: {e}")
    # ② 简历解析(补身份/手机)+ ③ 搬附件
    att = f.get("简历") if isinstance(f.get("简历"), list) else None
    data, fields, way = None, {}, "无简历附件"
    if att:
        try:
            data = fs.download_attachment(att[0])
            fields, way = resume.extract_fields(data, att[0].get("name", ""))
            upd = {}
            shen = fields.get("是否应届生", "")
            if shen in ("应届生", "非应届生"):
                upd["候选人身份"] = shen
            if not phone_written and fields.get("手机号"):
                upd["联系方式"] = fields["手机号"]
            if upd:
                fs.update_record(cfg.PROG_APP, cfg.PROG_TABLE, rid, upd)
            try:
                tok = fs.upload_media(att[0].get("name", "简历.pdf"), data, cfg.PROG_APP)
                fs.update_record(cfg.PROG_APP, cfg.PROG_TABLE, rid, {"简历": [{"file_token": tok}]})
            except Exception as e:
                log.warning(f"  {name} 简历附件搬运失败(需 drive 上传权限): {e}")
            log.info(f"  ✅ 规则①后台补全: {name} 身份={shen or '?'} ({way})")
        except Exception as e:
            log.warning(f"  {name} 简历后台补全失败: {e}")
    try:
        prog = fs.get_record(cfg.PROG_APP, cfg.PROG_TABLE, rid) or {}
        pf = prog.get("fields", {})
        editors, editor_names = _people(pf.get("一面面试官"))
        std_pos = patch.get("岗位") or _cell(pf.get("岗位")) or "岗位待定"
        fname = att[0].get("name", "简历.pdf") if att else "简历.pdf"
        url = mianping.generate(
            fs, name, std_pos, fields or f, data, fname,
            editor_ids=editors, editor_names=editor_names,
            source_eval_url=source_eval_url,
            category=patch.get("岗位大类") or _cell(pf.get("岗位大类")))
        fs.update_record(cfg.PROG_APP, cfg.PROG_TABLE, rid, {"面试评价": url})
        log.info(f"  ✅ 秒聘正式面评已新建: {name} → {url}")
    except Exception as e:
        log.warning(f"  {name} 秒聘正式面评新建失败: {e}")


# 字段选项 60s 缓存(每轮 rule1 都取会拖慢;选项极少变)
_opt_cache = {"at": 0, "v": None}


def _prog_options():
    import time as _t
    if _opt_cache["v"] and _t.time() - _opt_cache["at"] < 60:
        return _opt_cache["v"]
    v = (fs.field_options(cfg.PROG_APP, cfg.PROG_TABLE, "岗位"),
         fs.field_options(cfg.PROG_APP, cfg.PROG_TABLE, "岗位大类"),
         fs.field_options(cfg.PROG_APP, cfg.PROG_TABLE, "渠道"),
         fs.field_options(cfg.PROG_APP, cfg.PROG_TABLE, "简历筛选"))
    _opt_cache.update(at=_t.time(), v=v)
    return v


import threading as _threading
_sync_lock = _threading.RLock()  # 可重入:_save_state 也在锁内,防嵌套自锁
_inflight = set()  # 正在处理的候选人ID,防 webhook 与轮询并发建两条


def _try_claim(cid):
    """抢占某候选人的处理权:已同步过或正在处理→抢不到(返回False)。锁内实时读state,原子。"""
    with _sync_lock:
        st = _load_state()
        if cid in set(st.get("synced", [])) or cid in _inflight:
            return False
        _inflight.add(cid)
        return True


def _finish(cid, ok):
    """释放处理权;成功则落入 synced 白名单。"""
    with _sync_lock:
        _inflight.discard(cid)
        if ok:
            st = _load_state()
            s = set(st.get("synced", []))
            s.add(cid)
            st["synced"] = list(s)
            _write_state(st)  # 已在锁内,直接原子落盘;不走会覆盖 synced 的 _save_state


def _sync_one(full, opts, interviewer=None):
    """处理单条 AI-HR 约面记录 → 秒建进度表记录 + 简历后台补。full=带automatic的完整记录。
    interviewer=谁点约面的open_id。抢占锁防并发重复。返回是否新建。"""
    import threading
    f = full["fields"]
    cid = _cell(f.get("AIHR候选人ID")) or full["record_id"]
    if not _try_claim(cid):
        return False  # 已同步/正在处理,跳过(防 webhook×轮询 建两条)
    ok = False
    try:
        ok = _do_sync(full, opts, interviewer, cid, f)
    finally:
        _finish(cid, ok)
    return ok


def _do_sync(full, opts, interviewer, cid, f):
    """秒建(玄玄最高优先级:3秒进表):只填"不用解析就能拿到"的基本信息立刻建记录,
    岗位判定/面评标题/简历解析这些慢动作全丢后台线程补,不挡记录出现。"""
    name = _candidate_name(f.get("姓名"))
    positions, categories, channels, screen = opts
    phone = _cell(f.get("联系方式"))
    concl = _cell(f.get("AI HR结论"))
    if interviewer is None:
        interviewer = (full.get("last_modified_by") or {}).get("id")
    # 多维表格的 checkbox 默认值可能被配置成 true；新建候选人不能因此自动授权触达。
    # 只有 HR 在表格里明确勾选「AI触达」后，rule2 才允许调用触达服务。
    rec = {"姓名": name, "备忘录": "AI约面同步", "渠道": "AI-HR", "AI触达": False}
    if phone:
        rec["联系方式"] = phone
    if "通过" in concl and "通过" in screen:
        rec["简历筛选"] = "通过"
    if interviewer:
        rec["一面面试官"] = [{"id": interviewer}]
    if cfg.DRY_RUN:
        log.info(f"[DRY] 秒建: {json.dumps(rec, ensure_ascii=False)} (岗位/面评/简历后台补)")
        return True
    rid = fs.create_record(cfg.PROG_APP, cfg.PROG_TABLE, rec)
    log.info(f"⚡秒建: {name} ({rid}) —— 岗位/面评/简历后台补")
    _threading.Thread(target=_enrich_candidate,
                      args=(rid, name, f, opts, bool(phone)), daemon=True).start()
    # 白名单由 _sync_one 的 _finish(cid, ok=True) 落盘,这里不再手动 synced.add
    # (旧代码 synced.add(cid) 引用未定义名 → 真实建档必 NameError → ok 到不了 True → 白名单不落 → 才是重复建两条的真根因)
    return True


def handle_aihr_event(record_id, operator_open_id=None):
    """⚡事件驱动:AI-HR 某条记录变更 → 若是新约面则**立即**秒建进度表记录。
    operator_open_id=谁点的约面(飞书事件直接给,当一面面试官)。"""
    full = fs.get_record(cfg.AIHR_APP, cfg.AIHR_TABLE, record_id, automatic=True)
    if not full or _cell(full["fields"].get("HR评估")) != "约面":
        return
    _sync_one(full, _prog_options(), interviewer=operator_open_id)


def rule1_sync():
    """规则①(轮询兜底):事件驱动是主路径(handle_aihr_event);这里定期 search 约面补漏,
    防事件偶发丢失。search 只取约面不扫全表,只靠 state.synced 防重复。"""
    state = _load_state()
    synced = set(state["synced"])
    opts = _prog_options()
    records = fs.search_records(cfg.AIHR_APP, cfg.AIHR_TABLE, "HR评估", "is", "约面", limit=10000)
    done = 0
    for r in records:
        cid = _cell(r["fields"].get("AIHR候选人ID")) or r["record_id"]
        if cid in synced:
            continue
        full = fs.get_record(cfg.AIHR_APP, cfg.AIHR_TABLE, r["record_id"], automatic=True)
        if full and _sync_one(full, opts):
            done += 1
        if cfg.MAX_PER_CYCLE and done >= cfg.MAX_PER_CYCLE:
            break
    return done  # synced 由 _sync_one 抢占锁内更新,这里不再覆盖


def fetch_progress():
    """每轮只拉一次进度表(带 last_modified_by),各规则共用,别每条规则各扫一遍全表。"""
    return fs.list_records(cfg.PROG_APP, cfg.PROG_TABLE, automatic_fields=True)


def _at_of(record, f):
    """群提醒@谁:优先最后改记录的人(真人操作才有),兜底@一面面试官,都没有返回空串。"""
    at_id = (record.get("last_modified_by") or {}).get("id")
    if not at_id:
        iv = f.get("一面面试官")
        at_id = iv[0].get("id") if isinstance(iv, list) and iv else None
    return f'<at user_id="{at_id}"></at> ' if at_id else ""


def _remind(text):
    fs.send_group_text(cfg.REMIND_CHAT_ID, text)


# 触达前必须齐的信息(玄玄定的:勾了AI触达≠直接触达,缺信息先@人补齐)
_REACH_REQUIRED = ["联系方式", "岗位", "一面时间", "一面面试官"]


def _is_phone(s):
    import re as _re
    return bool(_re.fullmatch(r"1[3-9]\d{9}", _re.sub(r"[\s-]", "", s or "")))


def _invite(rid, f, round_name):
    """调触达服务发起某一轮的约面邀约。首轮=加好友+邀约;后续轮=同号重触达(老好友直接收新邀约)。
    联系方式栏语义(玄玄定)=「能联系上他的微信号」:默认手机号=微信号;人工校正后可能填的是微信号。
    是手机号→走 phone;不是→当微信号,phone 原样带 + wxid 字段(中台按类型选加友方式)。"""
    contact = _cell(f.get("联系方式")).strip()
    payload = {
        "dataId": rid,
        "phone": contact,
        "name": _candidate_name(f.get("姓名")),
        "position": _cell(f.get("岗位")),
        "interviewer": _cell(f.get(f"{round_name}面试官")),
        "interviewTime": str(f.get(f"{round_name}时间") or ""),  # 传毫秒字符串,宏佳侧parseInterviewTime认13位
        "round": round_name,
        "evalDoc": _cell(f.get("面试评价")),  # 面评链接:建日程时放进日程描述给面试官
    }
    if not _is_phone(contact):
        payload["wxid"] = contact  # 微信号加友,等中台支持
    requests.post(f"{cfg.REACH_URL}/reach", json=payload, timeout=30)


def rule2_reach():
    """规则②(高频快循环)：进度表【AI触达】勾选 → 前置自检必填信息 → 齐了才调触达服务加企微好友。
    提速:search 只取勾了AI触达的记录(不扫全表);取消勾选靠 reached 差集检测。
    缺信息:不触达,群里@点勾选的人报缺什么。重触达:联系方式人工校正后自动重发/取消再勾重发。
    幂等:reached 记 {记录ID: 触达时的联系方式}。"""
    state = _load_state()
    reached = state.get("reached")
    if isinstance(reached, list):
        reached = {rid: "" for rid in reached}
    state["reached"] = reached = reached or {}
    reminded = state.setdefault("reminded", {})
    invited = state.setdefault("round_invited", {})
    known_time = state.setdefault("known_time", {})
    # search 只取勾了 AI触达 的记录(复选框 is true)
    rows = fs.search_records(cfg.PROG_APP, cfg.PROG_TABLE, "AI触达", "is", "true")
    checked_ids = {r["record_id"] for r in rows}
    for rid in [k for k in list(reached) if k not in checked_ids]:
        reached.pop(rid, None)  # 取消勾选=撤销授权;再勾会重新触达
    done = 0
    for r in rows:
        f = r["fields"]
        rid = r["record_id"]
        contact_now = _cell(f.get("联系方式")).strip()
        if rid in reached:
            prev = reached[rid]
            if not prev or prev == contact_now or not contact_now:
                continue  # 已触达且号没变(或老数据没记号) → 不重复
            log.info(f"规则② {_cell(f.get('姓名'))} 联系方式已人工校正({prev}→{contact_now}),重新触达")
        name = _cell(f.get("姓名"))

        # ── 前置自检:该有的信息不齐就不触达,先@人补 ──
        missing = [k for k in _REACH_REQUIRED if not (_cell(f.get(k)) or f.get(k))]
        if missing:
            sig = ",".join(missing)
            if reminded.get(rid) != sig:
                at_rec = fs.get_record(cfg.PROG_APP, cfg.PROG_TABLE, rid, automatic=True) or r
                msg = (f"{_at_of(at_rec, f)}候选人【{name or rid}】勾了AI触达，但还缺：{('、'.join(missing))}。"
                       f"补齐后我会自动发起触达~")
                if cfg.DRY_RUN:
                    log.info(f"[DRY] 规则②缺信息提醒: {msg}")
                else:
                    try:
                        _remind(msg)
                        log.info(f"规则② {name} 缺{sig}，已群内提醒")
                    except Exception as e:
                        log.warning(f"  {name} 缺信息提醒发送失败: {e}")
                        continue  # 提醒没发出去,下轮重试
                reminded[rid] = sig
            continue

        # ── 信息齐了 → 首轮触达 ──
        if cfg.DRY_RUN:
            log.info(f"[DRY] 规则②→触达: {name}")
        else:
            try:
                _invite(rid, f, "一面")
                fs.update_record(cfg.PROG_APP, cfg.PROG_TABLE, rid, {"触达状态": "待触达"})
                log.info(f"规则②已触发触达: {name}")
            except Exception as e:
                log.warning(f"  {name} 触达调用失败: {e}")
                continue
        reached[rid] = contact_now
        invited[rid] = "一面"
        known_time[rid] = f.get("一面时间")
        reminded.pop(rid, None)
        done += 1
    _save_state(state)
    return done


def _sync_handover(rid, cur, name, known):
    """调触达服务 /handover 同步单条转人工状态,处理 201/无任务;成功更新 known + 触达状态。"""
    if cfg.DRY_RUN:
        log.info(f"[DRY] 规则⑤→转人工: {name} handover={cur}")
        known[rid] = cur
        return
    try:
        resp = requests.post(f"{cfg.REACH_URL}/handover",
                             json={"dataId": rid, "handover": cur}, timeout=15)
        j = resp.json() if resp.ok else {}  # NestJS POST 默认 201,只认 200 会把成功当失败
        if j.get("ok"):
            log.info(f"✅ 规则⑤转人工同步: {name} → {'人工接管' if cur else '恢复AI'} ({j.get('taskId')})")
            known[rid] = cur
            if cur:
                try:
                    fs.update_record(cfg.PROG_APP, cfg.PROG_TABLE, rid, {"触达状态": "转人工中"})
                except Exception:
                    pass
        elif j.get("msg", "").startswith("dataId"):
            log.info(f"  规则⑤: {name} 无触达任务,只记状态 handover={cur}")
            known[rid] = cur
        else:
            log.warning(f"  规则⑤ {name} 同步失败({resp.status_code}): {resp.text[:120]},下轮重试")
    except Exception as e:
        log.warning(f"  规则⑤ {name} 调触达服务失败: {e},下轮重试")


def rule5_handover():
    """规则⑤(高频快循环·转人工)：进度表【转人工】勾选状态变化 → 同步给触达服务。
    提速:search 只取勾了转人工的记录;取消勾选靠 known 差集检测。true=AI停;取消=恢复AI。
    幂等:known 记每条上次状态,只变化才调,失败不记、下轮重试。"""
    state = _load_state()
    known = state.setdefault("handover", {})
    rows = fs.search_records(cfg.PROG_APP, cfg.PROG_TABLE, "转人工", "is", "true")
    cur_true = {r["record_id"] for r in rows}
    done = 0
    for r in rows:  # 新勾上的
        rid = r["record_id"]
        if known.get(rid) is True:
            continue
        _sync_handover(rid, True, _cell(r["fields"].get("姓名")), known)
        if known.get(rid) is True:
            done += 1
    for rid in [k for k, v in list(known.items()) if v is True and k not in cur_true]:  # 取消勾选的
        _sync_handover(rid, False, rid, known)
        done += 1
    _save_state(state)
    return done


# 轮次链:上一轮反馈=通过 → 推进下一轮
_ROUNDS = [("一面", "二面"), ("二面", "三面")]


def rule7_rounds(records):
    """规则⑦(轮次推进)：X面反馈=通过 → 下一轮信息没齐就群里@人提醒排面;
    下一轮【时间+面试官】齐了 → 自动向候选人发下一轮邀约(老好友直接发,不再加好友)。
    授权模型:首轮勾【AI触达】=授权AI跟这个候选人全程沟通,后续轮不用再勾。
    门禁:没勾AI触达不动;转人工中不动;每记录每轮只邀约/提醒一次(state)。"""
    state = _load_state()
    reached = set(state["reached"])
    invited = state.setdefault("round_invited", {})
    r_reminded = state.setdefault("round_reminded", {})
    known_time = state.setdefault("known_time", {})
    done = 0
    for r in records:
        rid = r["record_id"]
        f = r["fields"]
        if rid not in reached:          # 首轮都没触达过的不归这里管
            continue
        if f.get("转人工"):              # 人工接管中,AI不推进
            continue
        name = _cell(f.get("姓名"))
        for prev, nxt in _ROUNDS:
            if _cell(f.get(f"{prev}反馈")) != "通过":
                continue
            if invited.get(rid) and _round_ge(invited[rid], nxt):
                continue  # 这一轮已经邀约过
            t, iv = f.get(f"{nxt}时间"), _cell(f.get(f"{nxt}面试官"))
            if t and iv:
                if cfg.DRY_RUN:
                    log.info(f"[DRY] 规则⑦→{nxt}邀约: {name}")
                else:
                    try:
                        _invite(rid, f, nxt)
                        fs.update_record(cfg.PROG_APP, cfg.PROG_TABLE, rid, {"触达状态": "已发邀约"})
                        _remind(f"候选人【{name}】{prev}通过,已自动发出{nxt}邀约(面试官:{iv})。")
                        log.info(f"规则⑦ {name} {nxt}邀约已发起")
                    except Exception as e:
                        log.warning(f"  {name} {nxt}邀约失败: {e}")
                        continue
                invited[rid] = nxt
                known_time[rid] = t
                done += 1
            else:
                mark = f"{nxt}缺排期"
                if r_reminded.get(rid) != mark:
                    lack = "、".join([x for x, v in ((f"{nxt}时间", t), (f"{nxt}面试官", iv)) if not v])
                    msg = f"{_at_of(r, f)}候选人【{name}】{prev}已通过,请排{nxt}:补【{lack}】,填好我自动给候选人发{nxt}邀约~"
                    if cfg.DRY_RUN:
                        log.info(f"[DRY] 规则⑦排面提醒: {msg}")
                    else:
                        try:
                            _remind(msg)
                            log.info(f"规则⑦ {name} {prev}通过缺{nxt}排期,已提醒")
                        except Exception as e:
                            log.warning(f"  {name} 排面提醒失败: {e}")
                            continue
                    r_reminded[rid] = mark
            break  # 一条记录一轮只推一步
    _save_state(state)
    return done


def _round_ge(a, b):
    order = {"一面": 1, "二面": 2, "三面": 3}
    return order.get(a, 0) >= order.get(b, 0)


def rule8_time_change(records):
    """规则⑧(改期联动)：已触达候选人的当前轮【X面时间】被改 → 自动重发该轮邀约(候选人收到新时间)
    + 群里通报。面试官/HR改表格时间=确认改期,不用学任何新操作。"""
    state = _load_state()
    reached = set(state["reached"])
    invited = state.setdefault("round_invited", {})
    known_time = state.setdefault("known_time", {})
    pending = state.setdefault("pending_time_change", {})
    settle_sec = 10
    done = 0
    for r in records:
        rid = r["record_id"]
        f = r["fields"]
        if rid not in reached or f.get("转人工"):
            continue
        rnd = invited.get(rid) or "一面"
        cur = f.get(f"{rnd}时间")
        if not cur:
            continue
        old = known_time.get(rid)
        if old is None:
            known_time[rid] = cur  # 首次登记,不触发
            continue
        if cur == old:
            pending.pop(rid, None)
            continue
        cur_key = str(cur)
        item = pending.get(rid)
        if not item or str(item.get("time")) != cur_key:
            # 面试官可能连续调整几次，先等一个短窗口，只处理最终时间。
            pending[rid] = {"time": cur, "old": old, "seen_at": _t.time()}
            continue
        if _t.time() - float(item.get("seen_at", 0)) < settle_sec:
            continue
        name = _cell(f.get("姓名"))
        if cfg.DRY_RUN:
            log.info(f"[DRY] 规则⑧改期: {name} {rnd} {old}→{cur}")
        else:
            try:
                # 优先直推新时间(已绑定会话秒到);还没聊过绑不上会话 → 退回重触达
                resp = requests.post(f"{cfg.REACH_URL}/notify",
                                     json={"dataId": rid, "phone": _cell(f.get("联系方式")).strip(),
                                           "interviewTime": str(cur), "round": rnd}, timeout=30)
                j = resp.json() if resp.ok else {}
                if j.get("ok"):
                    way = "已直接推送给候选人确认"
                elif j.get("retryReach"):
                    _invite(rid, f, rnd)
                    way = "候选人还没会话,已走重触达通知"
                elif j.get("conflict") or j.get("calendarCheckFailed") or j.get("calendarUpdateFailed"):
                    # 冲突/无法校验时回退表格时间，保证表格、任务和日程不出现两套时间。
                    fs.update_record(cfg.PROG_APP, cfg.PROG_TABLE, rid, {f"{rnd}时间": old})
                    _remind(f"{_at_of(r, f)}候选人【{name}】改期未生效：{j.get('msg') or '面试官日历校验失败'}。表格时间已恢复，请重新选择。")
                    known_time[rid] = old
                    pending.pop(rid, None)
                    done += 1
                    continue
                else:
                    raise RuntimeError(j.get("msg") or f"改期通知失败({resp.status_code})")
                fs.update_record(cfg.PROG_APP, cfg.PROG_TABLE, rid, {"触达状态": "已发邀约"})
                _remind(f"候选人【{name}】的{rnd}时间已改,{way}。")
                log.info(f"规则⑧ {name} {rnd}改期通知({way})")
            except Exception as e:
                log.warning(f"  {name} 改期通知失败: {e}")
                continue
        known_time[rid] = cur
        pending.pop(rid, None)
        done += 1
    _save_state(state)
    return done


def _score_number(value):
    if isinstance(value, bool):
        raise ValueError("布尔值不是分数")
    number = float(value)
    return int(number) if number.is_integer() else number


def _eval_score_errors(eval_data):
    """程序级兜底：单项不可越界、分项必须满分100且加总等于总分、结论须与分数一致。"""
    if not isinstance(eval_data, dict):
        return ["输出不是 JSON 对象"]
    dims = eval_data.get("分项打分")
    if not isinstance(dims, list) or not dims:
        return ["分项打分为空"]
    errors = []
    score_sum = 0
    max_sum = 0
    for index, dim in enumerate(dims, 1):
        try:
            score = _score_number(dim.get("得分"))
            maximum = _score_number(dim.get("满分"))
        except (AttributeError, TypeError, ValueError):
            errors.append(f"第{index}项分数不是数字")
            continue
        if maximum <= 0:
            errors.append(f"第{index}项满分必须大于0")
        if score < 0 or score > maximum:
            errors.append(f"第{index}项得分{score}超出0-{maximum}")
        score_sum += score
        max_sum += maximum
    try:
        total = _score_number(eval_data.get("总分"))
    except (TypeError, ValueError):
        errors.append("总分不是数字")
        total = None
    if max_sum != 100:
        errors.append(f"分项满分合计为{max_sum}，应为100")
    if total is not None and score_sum != total:
        errors.append(f"分项得分合计为{score_sum}，与总分{total}不一致")
    if total is not None:
        conclusion = str(eval_data.get("结论", "")).strip()
        expected = "不推" if total < 70 else "考虑一下" if total < 75 else "推"
        if not conclusion.startswith(expected):
            errors.append(f"总分{total}的结论应为「{expected}」")
    return errors


def _normalize_eval_scores(eval_data):
    """模型自纠仍失败时做保守归一化；结构不完整时拒绝猜测。"""
    dims = eval_data.get("分项打分")
    if not isinstance(dims, list) or not dims:
        raise ValueError("分项打分为空")
    normalized = []
    max_sum = 0
    for index, dim in enumerate(dims, 1):
        try:
            score = _score_number(dim.get("得分"))
            maximum = _score_number(dim.get("满分"))
        except (AttributeError, TypeError, ValueError):
            raise ValueError(f"第{index}项分数不是数字")
        if maximum <= 0:
            raise ValueError(f"第{index}项满分必须大于0")
        score = max(0, min(score, maximum))
        dim["得分"] = score
        dim["满分"] = maximum
        normalized.append(score)
        max_sum += maximum
    if max_sum != 100:
        raise ValueError(f"分项满分合计为{max_sum}，应为100")
    total = sum(normalized)
    eval_data["总分"] = total
    expected = "不推" if total < 70 else "考虑一下" if total < 75 else "推"
    eval_data["结论"] = f"{expected}，{total}分"
    errors = _eval_score_errors(eval_data)
    if errors:
        raise ValueError("；".join(errors))
    return eval_data


def _ask_valid_interview_eval(prompt):
    """最多让模型自纠一次；仍有纯分数错误则保守归一化，结构错误拒绝写入。"""
    retry_note = ""
    last_error = ""
    eval_data = None
    for _attempt in range(2):
        try:
            eval_data = doubao.parse_json(doubao.ask(prompt + retry_note))
        except Exception as e:
            last_error = f"JSON 解析失败: {e}"
        else:
            errors = _eval_score_errors(eval_data)
            if not errors:
                return eval_data
            last_error = "；".join(errors)
            retry_note = (
                "\n\n上一次输出未通过程序校验：" + last_error +
                "。请重新输出完整 JSON；每项得分不得超过满分，分项满分合计必须为100，"
                "分项得分之和必须等于总分，结论必须符合统一分数规则。"
            )
            continue
        retry_note = "\n\n上一次输出不是合法 JSON。请严格只输出完整 JSON，不要附加解释。"
    if eval_data is None:
        raise ValueError(last_error)
    return _normalize_eval_scores(eval_data)


def rule9_interview_eval(records):
    """规则⑨(面后AI面评,玄玄拍板的流程)：HR 往【逐字稿链接】贴面试逐字稿文档链接 →
    读逐字稿 → 用知识库面评Prompt(壳=固定输出结构+分数规则,实时读)+该岗位标准包打分 →
    写进该候选人面评文档「面试评价」的「一面：」下面 → 群里@一面面试官补人工结论。
    幂等:state.evaled 记 {rid: 链接},链接没变不重评;换链接(如更正)会重评。
    ⭐存量铁律(玄玄定,两次教训):新规则上线,表里已有的数据一律视为已处理,只管之后新增/变化的。"""
    state = _load_state()
    evaled = state.setdefault("evaled", {})
    evaled_modified = state.setdefault("evaled_modified", {})
    if not state.get("evaled_seeded"):
        # 首次运行:把所有已有逐字稿链接的行全部登记为已处理,零动作(存量是以前人工处理完的)
        n = 0
        for r in records:
            value = r["fields"].get("逐字稿链接")
            if _cell(value).strip():
                rid = r["record_id"]
                evaled[rid] = "SEED"
                evaled_modified[rid] = str(r.get("last_modified_time") or "")
                n += 1
        state["evaled_seeded"] = True
        state["evaled_card_migration_v1"] = True
        _save_state(state)
        log.info(f"规则⑨首启:预置存量逐字稿 {n} 条为已处理(不动作),只管之后新增")
        return 0
    if not state.get("evaled_card_migration_v1"):
        # PR#14 于此时间启用文档卡片链接恢复。升级前的历史卡片没有 state.evaled，
        # 不能因为“终于读到 URL”就被当成新任务；只保留此时间之后改过的记录待处理。
        card_rollout_ms = 1785307586000
        seeded = pending = 0
        for r in records:
            rid = r["record_id"]
            value = r["fields"].get("逐字稿链接")
            modified = str(r.get("last_modified_time") or "")
            if not _cell(value).strip():
                continue
            if rid in evaled:
                marker = evaled[rid]
                if not marker.startswith("BAD:"):
                    evaled[rid] = _canonical_transcript_link(marker)
                evaled_modified[rid] = modified
                continue
            try:
                modified_ms = int(r.get("last_modified_time") or 0)
            except (TypeError, ValueError):
                modified_ms = 0
            if modified_ms >= card_rollout_ms:
                pending += 1
                continue
            evaled[rid] = "SEED"
            evaled_modified[rid] = modified
            seeded += 1
        state["evaled_card_migration_v1"] = True
        _save_state(state)
        log.info(
            f"规则⑨卡片迁移:历史逐字稿 {seeded} 条登记为已处理，"
            f"保留上线后新增/变化 {pending} 条待生成"
        )
    done = 0
    for r in records:
        rid = r["record_id"]
        f = r["fields"]
        value = f.get("逐字稿链接")
        modified = str(r.get("last_modified_time") or "")
        marker = evaled.get(rid)
        if marker and evaled_modified.get(rid) == modified:
            continue
        link = _resolve_transcript_doc_url(
            rid, value, state, modified
        ) if _cell(value).strip() else ""
        if not link:
            continue
        if _eval_marker_matches(marker, link):
            evaled_modified[rid] = modified
            continue
        name, pos = _candidate_name(f.get("姓名")), _cell(f.get("岗位"))
        interviewer_ids, interviewer_names = _people(f.get("一面面试官"))
        if len(interviewer_names) != 1:
            log.warning(f"规则⑨ {name}：一面面试官应且只能选 1 人，当前={interviewer_names}，暂停生成")
            continue
        interviewer_name = interviewer_names[0]
        m = _RE_DOC.search(link)
        if not m:
            if evaled.get(rid) != f"BAD:{link}":
                log.warning(f"规则⑨ {name} 逐字稿链接读不了(要飞书文档链接): {link[:60]}")
                evaled[rid] = f"BAD:{link}"
                evaled_modified[rid] = modified
                _save_state(state)
            continue
        try:
            transcript_title, transcript = _read_transcript_meta(m.group(1))
        except Exception:
            try:  # wiki 链接:先换 obj_token 再读
                obj = fs.wiki_obj_token(m.group(1))
                transcript_title, transcript = _read_transcript_meta(obj)
            except Exception as e:
                log.warning(f"规则⑨ {name} 逐字稿读取失败: {e}")
                continue
        if len(transcript.strip()) < 200:
            log.warning(f"规则⑨ {name} 逐字稿内容过短({len(transcript)}字),跳过")
            evaled[rid] = _canonical_transcript_link(link)
            evaled_modified[rid] = modified
            _save_state(state)
            continue
        matched, reason = _verify_transcript_owner(
            name, interviewer_name, transcript_title, transcript, _interview_ms(f))
        if not matched:
            log.warning(f"规则⑨ {name} 逐字稿归属校验失败：{reason}；不生成面评")
            continue
        mp = _resolve_mianping_doc_url(
            rid, f.get("面试评价"), state
        )
        dm = _RE_DOC.search(mp)
        did = dm.group(1) if dm else ""
        if did and not evaled.get(rid):
            try:
                if mianping.round_has_eval(fs, did, "一面"):
                    evaled[rid] = _canonical_transcript_link(link)
                    evaled_modified[rid] = modified
                    log.info(f"规则⑨ {name}：面评文档已有一面结论，登记为已处理，不重复生成")
                    continue
            except Exception as e:
                log.warning(f"规则⑨ {name} 检查已有一面内容失败: {e}")
                continue
        shell = standards.prompt_shell(fs)
        if not shell.strip():
            # 知识库「AI面评Prompt」读失败时 prompt_shell 静默返回 ''：判断原则/写作风格/分数规则/
            # 固定输出结构全没了,只剩空 JSON 壳——模型照样出分,但质量无声塌方且看不出来。
            # 宁可这轮不评(不标 evaled),下轮知识库恢复了自动重试。
            log.warning(f"规则⑨ {name}：知识库面评Prompt读不到(壳为空)，本轮跳过不评，下轮重试")
            continue
        rubric = standards.rubric_for(fs, pos)
        prompt = (f"{shell}\n【当前岗位配置】\n{rubric or '(无专属配置,按岗位所属类别默认体系)'}\n\n"
                  f"【候选人】{name} 应聘岗位:{pos}\n【一面面试逐字稿】\n{transcript[:30000]}\n\n"
                  # 判断原则/写作风格/条数字数/分数规则一律以上面知识库 prompt 为准,这里不再重复,
                  # 只加一个最小 JSON 外壳(渲染飞书块需要结构化),字段严格对应其「八、固定输出结构」。
                  # 不引用知识库的章节号/标题(改章节号会静默失配);字段清单直接写在下面,
                  # 判断原则/写作风格/条数字数/分数规则仍全部以上面知识库 prompt 为准。
                  "按上面的规范评这场一面。**只输出 JSON**(不要任何其它文字),字段如下:\n"
                  '{"结论":"","一句话总结":"","优点":[],"缺点":[],"基本信息":"","求职进展":"",'
                  '"薪资状况及离职原因":"汇总逐字稿里明确提到的当前/期望薪资、到岗时间和每段离职原因；未提及的项目明确写未提及，不得推测",'
                  '"求职期望":"","工作情况":"","个人情况":"","总分":0,'
                  '"分项打分":[{"维度":"","得分":0,"满分":0,"简评":""}],'
                  '"补充判断":""}')
        if cfg.DRY_RUN:
            log.info(f"[DRY] 规则⑨面后面评: {name}")
            evaled[rid] = _canonical_transcript_link(link)
            evaled_modified[rid] = modified
            continue
        try:
            text = _ask_valid_interview_eval(prompt)
        except Exception as e:
            log.warning(f"规则⑨ {name} 打分失败: {e}")
            continue
        # 面评文档:字段里是链接就直接写;是深澜文本/为空就现建一份再写
        try:
            if not did:
                att = f.get("简历")
                data = fs.download_attachment(att[0]) if isinstance(att, list) and att else None
                fname = att[0].get("name", "简历.pdf") if isinstance(att, list) and att else "简历.pdf"
                fr = {}
                if data:
                    try:
                        fr, _ = resume.extract_fields(data, fname)  # 现建文档时重解析简历,初筛才有真材料
                    except Exception:
                        pass
                url = mianping.generate(
                    fs, name, pos, fr, data, fname,
                    editor_ids=interviewer_ids, editor_names=interviewer_names,
                    category=_cell(f.get("岗位大类")))
                fs.update_record(cfg.PROG_APP, cfg.PROG_TABLE, rid, {"面试评价": url})
                state.setdefault("mianping_docs", {})[rid] = url
                did = _RE_DOC.search(url).group(1)
            where = mianping.insert_round_eval(
                fs, did, "一面", text, interviewer_name=interviewer_name)
            log.info(f"✅ 规则⑨ {name} 一面AI面评已写入面评文档({where})，未发群(反馈形式待定)")
            evaled[rid] = _canonical_transcript_link(link)
            evaled_modified[rid] = modified
            done += 1
        except Exception as e:
            log.warning(f"规则⑨ {name} 写入面评失败: {e}")
            continue
    _save_state(state)
    return done


import re as _re_mod
_RE_DOC = _re_mod.compile(r"/(?:docx|docs|wiki)/([A-Za-z0-9]{20,})")


def _mianping_signature(position, interviewer_names):
    interviewer = "、".join(x.strip() for x in interviewer_names if x.strip())
    return f"{position.strip()}|{interviewer}|cell:url-only-v1"


def _mianping_cell(title, url):
    """表格只写原始 URL，由飞书文档卡片展示当前标题。"""
    return url


def _resolve_mianping_doc_url(rid, value, state):
    """拿面评文档 URL。

    文本字段里的 URL 被飞书转成文档卡片后，bitable v1 只返回展示标题。
    优先使用原值或已持久化映射；历史记录仅在标题完全匹配且唯一时通过
    用户身份文档搜索恢复，避免同名文档串档。
    """
    docs = state.get("mianping_docs", {})
    url = _doc_link(value)
    if not url and _cell(value).strip():
        url = _rich_record_doc_link(rid, "面试评价")
    url = url or docs.get(rid, "")
    if url:
        state.setdefault("mianping_docs", {})[rid] = url
        return url

    display_title = _cell(value).strip()
    if not display_title.startswith("面试评价-"):
        return ""
    try:
        global _fu
        if _fu is None:
            from feishu_user import FeishuUser
            _fu = FeishuUser()
        if not _fu.authorized():
            return ""
        exact = [
            item for item in _fu.search_docs(display_title, count=20)
            if item.get("title") == display_title and item.get("token")
        ]
    except Exception as e:
        log.warning(f"  面评文档搜索失败({display_title}): {e}")
        return ""
    if len(exact) != 1:
        if exact:
            log.warning(f"  面评文档精确命中 {len(exact)} 份，放弃避免串档: {display_title}")
        return ""
    url = f"https://juzihudong.feishu.cn/docx/{exact[0]['token']}"
    state.setdefault("mianping_docs", {})[rid] = url
    return url


def rule4_position_correction(records):
    """校正联动：后补岗位或一面面试官时，同步秒聘自建面评的标题与一面标题。"""
    done = 0
    state = _load_state()
    meta = state.setdefault("mianping_meta", {})
    state_dirty = False
    for r in records:
        f = r["fields"]
        if "手动简历·AI解析" not in _cell(f.get("备忘录")):
            continue
        rid = r["record_id"]
        name, pos = _cell(f.get("姓名")), _cell(f.get("岗位"))
        _interviewer_ids, interviewer_names = _people(f.get("一面面试官"))
        signature = _mianping_signature(pos, interviewer_names)
        if meta.get(rid) == signature:
            continue
        old_url = state.get("mianping_docs", {}).get(rid, "")
        url = _resolve_mianping_doc_url(rid, f.get("面试评价"), state)
        if url and url != old_url:
            state_dirty = True
        if not (name and pos and "/docx/" in url):
            continue
        doc_id = url.rstrip("/").split("/docx/")[-1].split("?")[0]
        expect = f"面试评价-{pos}-{name}"
        try:
            title = fs.get_doc_title(doc_id)
        except Exception:
            continue
        if not title.startswith("面试评价-"):
            continue
        interviewer = "、".join(interviewer_names)
        if cfg.DRY_RUN:
            log.info(f"[DRY] 面评信息同步: 标题 {title} → {expect}，一面={interviewer or '空'}")
            done += 1
            continue
        else:
            try:
                changed = mianping.resync(
                    fs, doc_id, name, pos, {}, interviewer_name=interviewer,
                    current_title=title)
                expected_cell = _mianping_cell(expect, url)
                if _cell(f.get("面试评价")).strip() != expected_cell:
                    fs.update_record(
                        cfg.PROG_APP, cfg.PROG_TABLE, rid,
                        {"面试评价": expected_cell})
                    changed.append("table")
            except Exception as e:
                log.warning(f"  {name} 面评信息同步失败: {e}")
                continue
        meta[rid] = signature
        state_dirty = True
        if changed:
            log.info(f"✅ 面评信息同步: {name} ({'、'.join(changed)})")
            done += 1
    if state_dirty and not cfg.DRY_RUN:
        _save_state(state)
    return done


def rule3_manual_resume(records):
    """链路B：HR 手动往进度表丢一份简历(空白行只有附件) → 读简历自动填字段。
    只碰「有简历附件 + 姓名为空 + 备忘录为空」的行，绝不动任何已有记录。"""
    positions = fs.field_options(cfg.PROG_APP, cfg.PROG_TABLE, "岗位")
    categories = fs.field_options(cfg.PROG_APP, cfg.PROG_TABLE, "岗位大类")
    channels = fs.field_options(cfg.PROG_APP, cfg.PROG_TABLE, "渠道")
    done = 0
    for r in records:
        f = r["fields"]
        att = f.get("简历")
        if not (isinstance(att, list) and att):
            continue
        if _cell(f.get("姓名")):        # 已有姓名 = 不是空白手动行，保护已有记录
            continue
        memo = _cell(f.get("备忘录"))
        if "手动简历" in memo or "AI约面同步" in memo:
            continue
        try:
            data = fs.download_attachment(att[0])
            fields, way = resume.extract_fields(data, att[0].get("name", ""))
        except Exception as e:
            log.warning(f"手动简历解析失败: {e}")
            continue
        # 手动上传简历只负责建档和解析，不隐式授权 AI 联系候选人。
        rec = {"备忘录": "手动简历·AI解析", "AI触达": False}
        if fields.get("姓名"):
            rec["姓名"] = fields["姓名"]
        if fields.get("手机号"):
            rec["联系方式"] = fields["手机号"]
        if fields.get("是否应届生") in ("应届生", "非应届生"):
            rec["候选人身份"] = fields["是否应届生"]
        # 岗位判断：先信 BOSS 简历文件名里的【岗位_...】(候选人真实投递岗位，最权威)，
        # 抓不到再退回读简历正文猜的方向。
        pos_hint = resume.position_from_filename(att[0].get("name", ""))
        boss = pos_hint or fields.get("求职意向岗位", "") or fields.get("推测岗位方向", "")
        if boss:
            j = doubao.classify_position(boss, "手动上传", positions, categories, channels)
            if j.get("岗位") in positions:
                rec["岗位"] = j["岗位"]
            if j.get("大类") in categories:
                rec["岗位大类"] = j["大类"]
        # 生成面评文档（手动简历没深澜面评，豆包按模板生成一份）；pos_hint 让管培生等分方向选对标准包
        if not cfg.DRY_RUN:
            try:
                editors, editor_names = _people(f.get("一面面试官"))
                url = mianping.generate(
                    fs, rec.get("姓名", ""), rec.get("岗位", ""), fields, data,
                    att[0].get("name", "简历.pdf"), position_hint=pos_hint,
                    editor_ids=editors, editor_names=editor_names,
                    category=rec.get("岗位大类", ""))
                title = f"面试评价-{rec.get('岗位') or 'xx岗位'}-{rec.get('姓名') or 'xxx'}"
                rec["面试评价"] = _mianping_cell(title, url)
            except Exception as e:
                log.warning(f"面评生成失败: {e}")
        log.info(f"手动简历解析({way}): {fields.get('姓名', '?')} 手机={fields.get('手机号', '')} 身份={fields.get('是否应届生', '')}")
        if cfg.DRY_RUN:
            log.info(f"[DRY] 链路B→填: {json.dumps(rec, ensure_ascii=False)}")
        else:
            fs.update_record(cfg.PROG_APP, cfg.PROG_TABLE, r["record_id"], rec)
            url = _doc_link(rec.get("面试评价", ""))
            if url:
                state = _load_state()
                state.setdefault("mianping_docs", {})[r["record_id"]] = url
                state.setdefault("mianping_meta", {})[r["record_id"]] = \
                    _mianping_signature(rec.get("岗位", ""), editor_names)
                _save_state(state)
            log.info(f"✅ 手动简历已识别填充: {rec.get('姓名', '?')} ({r['record_id']})")
        done += 1
    return done


# ============ 规则⑩ 逐字稿自动收集（全自动·用户身份，2026-07-23）============
# 背景：app 身份读不了人拥有的妙记（飞书把 app 当"非组织成员"，组织内可见只对人开放）。
#       用【用户身份】搜+读真实面试的「文字记录」文档（已用句子局长用户 token 在真实逐字稿上实测通）。
# 链路：面试结束 → 妙记生成「文字记录:线上面试-{岗位}-{姓名}」→ 本规则用户身份按标题搜到 →
#       把文档链接写进【逐字稿链接】→ 触发已有规则⑨自动出面评。全程零人工。
# 已接进 main.py cycle_slow（在规则⑨之前跑）。用户 scope+redirect 已开、服务账号(玄玄HR账号)已OAuth、
# token 落 data/user_token.json 自动续。seeding 铁律：首启把"已发生过的面试"全视为已处理，绝不回填历史（防刷屏）。
_fu = None
_TRANSCRIPT_MIN_AGE = 30 * 60      # 面试结束多久后才去搜（妙记生成+索引要时间）
_TRANSCRIPT_GIVEUP = 7 * 86400     # 面试过去这么久还没搜到就放弃（没开录制/无妙记）


def _read_transcript(doc_id):
    """读逐字稿正文：优先用户身份(能读妙记「文字记录」文档,app 读不了)，
    未授权/失败回退应用身份(能读 app 自建或被分享的文档)。规则⑨/⑩共用。"""
    global _fu
    try:
        if _fu is None:
            from feishu_user import FeishuUser
            _fu = FeishuUser()
        if _fu.authorized():
            return _fu.read_doc(doc_id)
    except Exception as e:
        log.warning(f"用户身份读逐字稿失败,回退app: {e}")
    return fs.read_doc_content(doc_id)


def _read_transcript_meta(doc_id):
    """读逐字稿标题+正文；归属校验必须同时使用，不能只看“链接能打开”。"""
    global _fu
    try:
        if _fu is None:
            from feishu_user import FeishuUser
            _fu = FeishuUser()
        if _fu.authorized():
            return _fu.doc_title(doc_id), _fu.read_doc(doc_id)
    except Exception as e:
        log.warning(f"用户身份读逐字稿标题/正文失败,回退app: {e}")
    return fs.doc_title(doc_id), fs.read_doc_content(doc_id)


def _verify_transcript_owner(name, interviewer, title, transcript, interview_ms=None):
    """硬校验逐字稿归属。信息不足时宁可不评，不让面评串候选人。"""
    import re
    import datetime
    name = _candidate_name(name)
    interviewer = (interviewer or "").strip()
    title = title or ""
    transcript = transcript or ""
    if not name:
        return False, "候选人姓名为空"
    title_hit = re.search(
        rf"(?<![\u3400-\u9fffA-Za-z0-9]){re.escape(name)}"
        rf"(?![\u3400-\u9fffA-Za-z0-9])",
        title,
    )
    candidate_hit = title_hit or re.search(
        rf"(?:@|^|\n)\s*{re.escape(name)}(?:\s+\d{{1,2}}:\d{{2}}|\s*[:：])",
        transcript)
    if not candidate_hit:
        return False, f"标题和说话人标记均未出现候选人全名「{name}」"
    # 妙记常把组织者/面试官显示为空白说话人，不能用“正文必须出现面试官姓名”做硬门槛。
    # interviewer 参数只用于调用语义说明；一面标题始终从表格人员字段取，不从逐字稿猜。
    if interview_ms:
        md = re.search(r"(\d{4})年(\d{1,2})月(\d{1,2})日", title)
        if md:
            doc_day = datetime.datetime(*map(int, md.groups())).date()
            interview_day = datetime.datetime.fromtimestamp(
                int(interview_ms) / 1000).date()
            if abs((doc_day - interview_day).days) > 3:
                return False, f"文档日期 {doc_day} 与一面日期 {interview_day} 相差超过3天"
    return True, "候选人及日期校验通过；面试官取表格字段"


def _interview_ms(f):
    """读【一面时间】为毫秒时间戳（字段可能是数字/字符串），拿不到返回 None。"""
    v = f.get("一面时间")
    if isinstance(v, (int, float)):
        return int(v)
    s = _cell(v).strip()
    return int(s) if s.isdigit() else None


def rule10_collect_transcript(records):
    """逐字稿自动收集（用户身份）。见本节顶部说明。"""
    import time as _t
    global _fu
    if _fu is None:
        from feishu_user import FeishuUser
        _fu = FeishuUser()
    if not _fu.authorized():
        log.warning("规则⑩：用户身份未授权，跳过（先跑 oauth_bootstrap.py）")
        return 0
    now_ms = int(_t.time() * 1000)
    state = _load_state()
    done = state.setdefault("transcript", {})   # {rid: 写入的链接}
    # —— seeding：首启把"已发生过的面试/已有逐字稿"全登记为已处理，只管之后新完成的面试 ——
    if not state.get("transcript_seeded"):
        if not records:
            return 0  # 拉表为空(疑拉表失败)不 seeding,否则漏掉的历史面试下轮会被回填刷屏
        n = 0
        for r in records:
            f = r["fields"]
            past = (_interview_ms(f) or 0) and _interview_ms(f) < now_ms
            value = f.get("逐字稿链接")
            existing = _resolve_transcript_doc_url(
                r["record_id"], value, state, r.get("last_modified_time")
            ) if _cell(value).strip() else ""
            if existing or past:
                done[r["record_id"]] = "SEED"
                n += 1
        state["transcript_seeded"] = True
        _save_state(state)
        log.info(f"规则⑩首启：预置存量 {n} 条为已处理（不回填历史），只管之后新完成的面试")
        return 0
    eligible = []
    for r in records:
        rid, f = r["record_id"], r["fields"]
        value = f.get("逐字稿链接")
        existing = _resolve_transcript_doc_url(
            rid, value, state, r.get("last_modified_time")
        ) if _cell(value).strip() else ""
        if rid in done or existing:
            continue
        name = _candidate_name(f.get("姓名"))
        t_ms = _interview_ms(f)
        if not name or not t_ms:
            continue
        age = now_ms - t_ms
        if age < _TRANSCRIPT_MIN_AGE * 1000:
            continue                              # 面试还没结束/刚结束，等妙记生成
        if age > _TRANSCRIPT_GIVEUP * 1000:
            done[rid] = "GIVEUP"; _save_state(state)
            log.info(f"规则⑩ {name}：面试过去 >{_TRANSCRIPT_GIVEUP//86400} 天仍无文字记录，放弃（未开录制?）")
            continue
        eligible.append(r)
    if not eligible:
        return 0

    # 自动搜索可能一次耗时数秒。每轮只搜一人并轮转，避免它长期占住主循环。
    cursor = state.get("transcript_search_cursor")
    start = 0
    if cursor:
        for index, r in enumerate(eligible):
            if r["record_id"] == cursor:
                start = (index + 1) % len(eligible)
                break
    r = eligible[start]
    rid, f = r["record_id"], r["fields"]
    name = _candidate_name(f.get("姓名"))
    t_ms = _interview_ms(f)
    state["transcript_search_cursor"] = rid
    _save_state(state)
    n = 0
    try:
        hit = _fu.find_transcript(name, _cell(f.get("岗位")), t_ms)
    except Exception as e:
        log.warning(f"规则⑩ {name} 搜文字记录失败（用户 token?）: {e}")
        return 0
    if not hit:
        return 0
    _title, _tok, url = hit
    if cfg.DRY_RUN:
        log.info(f"[DRY] 规则⑩ {name} → 找到文字记录 {_title}，将写【逐字稿链接】{url}（DRY 不落 state）")
        return 0
    try:
        fs.update_record(cfg.PROG_APP, cfg.PROG_TABLE, rid, {"逐字稿链接": url})
        done[rid] = url
        state.setdefault("transcript_docs", {})[rid] = url
        _save_state(state); n += 1
        log.info(f"✅ 规则⑩ {name} 逐字稿链接已自动填入（{_title}）→ 规则⑨将出面评")
    except Exception as e:
        log.warning(f"规则⑩ {name} 写【逐字稿链接】失败: {e}")
    return n
