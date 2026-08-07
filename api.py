"""对外 HTTP 接口(触达服务 → 表格服务,按 docs/触达服务接口文档.md 约定)。
分工铁律:触达服务不碰表格,回填进度/标记转人工都调这里;本服务不碰 Mongo/不对外发消息。
- POST /progress/backfill  回填进度/备忘录 {dataId?, phone?, event, note, status?, interviewTime?, meetingLink?}
- POST /progress/handover  转人工 {dataId?, phone?, reason, reasonText, candidateReply?}
- POST /table-event        AI-HR 表自动化回调(HR评估变约面 → 秒建)
- GET  /health             探活(无需鉴权)
- GET  /kb                 候选人FAQ知识库文本
- GET  /candidate          候选人卡片(纯读,聚合聊天侧边栏用)?dataId=|phone=  ⚠需 X-AIHR-Token
- GET  /candidate/resume   简历附件流式代理(飞书原始 url 需 Bearer 头,浏览器点不开)⚠需 X-AIHR-Token
"""
import json
import logging
import re
import secrets
import threading
from datetime import datetime, timezone, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, quote
from config import cfg
from feishu import Feishu

log = logging.getLogger("api")
fs = Feishu()
_CST = timezone(timedelta(hours=8))


def _cell(v):
    if isinstance(v, list):
        return " ".join((x.get("text") or x.get("name", "")) if isinstance(x, dict) else str(x) for x in v)
    if isinstance(v, dict):
        return v.get("text") or v.get("link") or ""
    return v if isinstance(v, str) else ""


def _link(v):
    """取超链接单元格的 url(面试评价/逐字稿这类字段,侧边栏要能点开,所以优先返回 link)。"""
    if isinstance(v, dict):
        return v.get("link") or v.get("url") or v.get("text") or ""
    if isinstance(v, list):
        for x in v:
            if isinstance(x, dict) and (x.get("link") or x.get("url")):
                return x.get("link") or x.get("url")
        return _cell(v)
    return v if isinstance(v, str) else ""


def _auth_ok(headers):
    """只读候选人接口鉴权:共享 token(X-AIHR-Token)。
    cfg.API_TOKEN 未配置时 fail-closed 一律拒绝——该接口返回手机号等 PII,不能裸奔公网。
    headers 支持 dict 与 http.client.HTTPMessage(后者查找不区分大小写)。"""
    tok = (cfg.API_TOKEN or "").strip()
    if not tok:
        return False
    got = (headers.get("X-AIHR-Token") or "").strip()
    return bool(got) and secrets.compare_digest(got, tok)


def _candidate(data_id, phone):
    """候选人卡片(纯读)。按 dataId/手机号定位进度表,返回聚合聊天侧边栏展示字段。
    严格只读:不写表、不推进任何状态。简历附件只给自家代理路径(飞书原始 url 需 Bearer 头,
    浏览器直接点打不开),真正下载走 /candidate/resume。"""
    if not str(data_id or "").strip() and not str(phone or "").strip():
        return {"found": False}
    rid, f = _locate(data_id, phone)
    if not rid:
        return {"found": False}
    att = f.get("简历") if isinstance(f.get("简历"), list) else None
    first = att[0] if att else None
    return {
        "found": True,
        "dataId": rid,
        "name": _cell(f.get("姓名")),
        "contact": _cell(f.get("联系方式")),
        "position": _cell(f.get("岗位")),
        "positionCategory": _cell(f.get("岗位大类")),
        "identity": _cell(f.get("候选人身份")),
        "channel": _cell(f.get("渠道")),
        "screening": _cell(f.get("简历筛选")),
        "interviewer": _cell(f.get("一面面试官")),
        "reachStatus": _cell(f.get("触达状态")),
        "memo": _cell(f.get("备忘录")),
        "evalDoc": _link(f.get("面试评价")),
        "transcript": _link(f.get("逐字稿链接")),
        "hasResume": bool(first),
        "resumeName": (first.get("name") or "") if first else "",
        "resumeUrl": f"/candidate/resume?dataId={rid}" if first else "",
    }


def _resume_bytes(data_id, phone):
    """取简历附件原始字节 + 文件名。返回 (bytes, name) 或 (None, '')。"""
    rid, f = _locate(data_id, phone)
    if not rid:
        return None, ""
    att = f.get("简历") if isinstance(f.get("简历"), list) else None
    if not att:
        return None, ""
    return fs.download_attachment(att[0]), (att[0].get("name") or "简历.pdf")


def _locate(data_id, phone):
    """按 dataId 直查定位进度表记录,缺/找不到再按手机号(联系方式)服务端搜索兜底。
    都是单次 API(不拉全表),亚秒返回。返回 (record_id, fields) 或 (None, None)。"""
    if data_id:
        r = fs.get_record(cfg.PROG_APP, cfg.PROG_TABLE, data_id)
        if r:
            return r["record_id"], r["fields"]
    if phone:
        s = str(phone).strip()
        digits = re.sub(r"\D", "", s)
        # 联系方式栏可能是手机号也可能是微信号:纯数字按后11位清洗,微信号原样匹配
        p = digits[-11:] if len(digits) >= 11 and digits == s.replace(" ", "").replace("-", "") else s
        if p:
            for r in fs.search_records(cfg.PROG_APP, cfg.PROG_TABLE, "联系方式", "contains", p):
                return r["record_id"], r["fields"]
    return None, None


def _parse_time_ms(s):
    """'2026-07-21 14:00' / 毫秒时间戳 → 毫秒时间戳(int)。解析不了返回 None。"""
    if s is None or s == "":
        return None
    if isinstance(s, (int, float)) or (isinstance(s, str) and s.isdigit()):
        v = int(s)
        return v if v > 10**12 else v * 1000  # 秒级也兼容
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M", "%Y-%m-%d"):
        try:
            return int(datetime.strptime(str(s).strip(), fmt).replace(tzinfo=_CST).timestamp() * 1000)
        except ValueError:
            continue
    return None


def _append_memo(old, line):
    stamp = datetime.now(_CST).strftime("%m-%d %H:%M")
    entry = f"[{stamp} 触达] {line}"
    return f"{old}\n{entry}" if old else entry


def _write_async(rid, name, upd, tag):
    """写表放后台线程:触达侧拿到 ok 即可往下走,不被写表耗时阻塞(宏佳联调要求)。"""
    def run():
        try:
            fs.update_record(cfg.PROG_APP, cfg.PROG_TABLE, rid, upd)
            log.info(f"✅ {tag} 已写表 {name or rid}")
        except Exception as e:
            log.error(f"{tag} 异步写表失败 {name or rid}: {e}")
    threading.Thread(target=run, daemon=True).start()


# 触达服务的事件/状态 → 进度表【触达状态】单选(与表里选项一字不差)
_STATUS_MAP = {
    "ADD_SENT": "已发好友申请", "ADDING": "已发好友申请",
    "CONFIRMED": "已加上好友",
    "WELCOMED": "已发邀约",
    "INTENT_ACCEPT": "已确认", "SCHEDULE_OK": "已确认",
    "INTENT_RESCHEDULE": "要改期",
    "INTENT_REJECT": "已拒绝",
    "ADD_FAILED": "触达失败", "SEND_FAILED": "触达失败",
    "HANDOVER": "转人工中",
}


def _at_interviewer(f):
    iv = f.get("一面面试官")
    at_id = iv[0].get("id") if isinstance(iv, list) and iv else None
    return f'<at user_id="{at_id}"></at> ' if at_id else ""


def _backfill(body):
    rid, f = _locate(body.get("dataId"), body.get("phone"))
    if not rid:
        return {"ok": False, "msg": "dataId/phone 都定位不到进度表记录"}
    note = (body.get("note") or "").strip() or (body.get("event") or "")
    if body.get("meetingLink"):
        note += f" 会议链接:{body['meetingLink']}"
    upd = {"备忘录": _append_memo(_cell(f.get("备忘录")), note)}
    st = _STATUS_MAP.get((body.get("status") or body.get("event") or "").upper())
    if st:
        upd["触达状态"] = st
    ts = _parse_time_ms(body.get("interviewTime"))
    if ts:
        rd0 = body.get("round") or "一面"
        upd[f"{rd0}时间" if rd0 in ("一面", "二面", "三面") else "一面时间"] = ts
    # 候选人给出了期望的改期时间 → 置"要改期" + 群里@一面面试官拍板(改一面时间=拍板,规则⑧自动通知候选人)
    if body.get("expectTime"):
        upd["触达状态"] = "要改期"
        try:
            fs.send_group_text(cfg.REMIND_CHAT_ID,
                f"{_at_interviewer(f)}候选人【{_cell(f.get('姓名')) or rid}】期望把面试改到【{body['expectTime']}】。"
                f"同意就把表格里的一面时间改成它;不方便就改成你方便的时间。改完我会自动通知候选人确认~")
        except Exception as e:
            log.warning(f"改期拍板提醒发送失败: {e}")
    # 双方约成(候选人确认时间) → 勾【X面】复选框(=双方达成一致) + 群里@面试官报喜
    ev = (body.get("status") or body.get("event") or "").upper()
    if "INTENT_ACCEPT" in ev or ev == "SCHEDULE_OK":
        rd = body.get("round") or "一面"
        if rd in ("一面", "二面", "三面"):
            upd[rd] = True
        t = _parse_time_ms(body.get("interviewTime"))
        when = datetime.fromtimestamp(t / 1000, _CST).strftime("%m月%d日 %H:%M") if t else ""
        link = f" 会议链接:{body['meetingLink']}" if body.get("meetingLink") else ""
        try:
            fs.send_group_text(cfg.REMIND_CHAT_ID,
                f"{_at_interviewer(f)}✅【{rd}约成】候选人【{_cell(f.get('姓名')) or rid}】已确认{rd}时间"
                f"{('【' + when + '】') if when else ''}。日程已建、面评在日程描述里。{link}")
        except Exception as e:
            log.warning(f"约成通知发送失败: {e}")
    name = _cell(f.get("姓名"))
    if cfg.DRY_RUN:
        log.info(f"[DRY] backfill {rid}: {json.dumps(upd, ensure_ascii=False)[:150]}")
    else:
        _write_async(rid, name, upd, "backfill")
    log.info(f"backfill {name or rid}: {body.get('event', '')} {note[:60]}")
    return {"ok": True, "dataId": rid}


def _handover(body):
    rid, f = _locate(body.get("dataId"), body.get("phone"))
    if not rid:
        return {"ok": False, "msg": "dataId/phone 都定位不到进度表记录"}
    reason = body.get("reason") or ""
    line = f"【转人工|{reason}】{body.get('reasonText') or ''}"
    if body.get("candidateReply"):
        line += f" 候选人原话:「{body['candidateReply']}」"
    upd = {"转人工": True, "触达状态": "转人工中", "备忘录": _append_memo(_cell(f.get("备忘录")), line)}
    name = _cell(f.get("姓名"))
    if cfg.DRY_RUN:
        log.info(f"[DRY] handover {rid}: {line}")
        return {"ok": True, "dataId": rid}
    try:  # 群里@面试官:转人工了,去秒回工作台接手
        fs.send_group_text(cfg.REMIND_CHAT_ID,
            f"{_at_interviewer(f)}👤【转人工】候选人【{name or rid}】:{body.get('reasonText') or reason}。"
            f"表格已勾【转人工】,请到秒回工作台接手;处理完取消勾选即恢复AI。")
    except Exception as e:
        log.warning(f"转人工群通知失败: {e}")
    _write_async(rid, name, upd, "handover")
    log.info(f"handover {name or rid}: {reason} {body.get('reasonText', '')[:60]}")
    return {"ok": True, "dataId": rid}


# ── 候选人FAQ知识库(飞书表=单一真源,HR改表2分钟内生效) ──
_KB_TTL = 120
_kb_cache = {"text": "", "at": 0.0}


def _load_kb():
    """从进度表 base 的「候选人FAQ知识库」数据表实时拼知识库文本(启用=true),120s 缓存。"""
    import time as _t
    if _kb_cache["text"] and _t.time() - _kb_cache["at"] < _KB_TTL:
        return _kb_cache["text"]
    rows = fs.list_records(cfg.PROG_APP, cfg.KB_TABLE)
    buckets = {"红线": [], "口径": [], "语气": [], "问答": []}
    for r in rows:
        f = r["fields"]
        if not f.get("启用"):
            continue
        q, a = _cell(f.get("问题")), _cell(f.get("答案"))
        t = _cell(f.get("类型")) or "问答"
        if not a:
            continue
        buckets.setdefault(t, []).append((q, a))
    parts = []
    if buckets["红线"]:
        parts.append("【红线(绝对不能违反)】\n" + "\n".join(f"- {a}" for _, a in buckets["红线"]))
    if buckets["口径"]:
        parts.append("【对外口径】\n" + "\n".join(f"- {a}" for _, a in buckets["口径"]))
    if buckets["语气"]:
        parts.append("【语气与风格】\n" + "\n".join(a for _, a in buckets["语气"]))
    if buckets["问答"]:
        parts.append("【常见问答】\n" + "\n".join(f"Q:{q}\nA:{a}" for q, a in buckets["问答"]))
    text = "\n\n".join(parts)
    _kb_cache.update(text=text, at=_t.time())
    return text


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # 静音默认访问日志,统一走 logging
        pass

    def _send(self, code, obj):
        data = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_file(self, data, name):
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        # filename* 用 RFC5987 编码,中文名不乱码
        self.send_header("Content-Disposition",
                         f"inline; filename*=UTF-8''{quote(name)}")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urlparse(self.path)
        path = u.path.rstrip("/")
        if path in ("", "/health"):
            return self._send(200, {"ok": True, "service": "aihr-table", "dry_run": cfg.DRY_RUN})
        if path == "/kb":
            try:
                return self._send(200, {"ok": True, "kb": _load_kb()})
            except Exception as e:
                return self._send(500, {"ok": False, "msg": str(e)})
        # 只读候选人卡片 / 简历附件:含 PII,必须带 X-AIHR-Token
        if path in ("/candidate", "/candidate/resume"):
            if not _auth_ok(self.headers):
                return self._send(401, {"ok": False, "msg": "unauthorized"})
            q = parse_qs(u.query)
            data_id = (q.get("dataId") or [""])[0]
            phone = (q.get("phone") or [""])[0]
            try:
                if path == "/candidate":
                    return self._send(200, _candidate(data_id, phone))
                data, name = _resume_bytes(data_id, phone)
                if not data:
                    return self._send(404, {"ok": False, "msg": "无简历附件"})
                return self._send_file(data, name)
            except Exception as e:
                log.error(f"接口异常 {self.path}: {e}")
                return self._send(500, {"ok": False, "msg": str(e)})
        return self._send(404, {"ok": False, "msg": "not found"})

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            return self._send(400, {"ok": False, "msg": "body 不是合法 JSON"})
        try:
            if self.path.rstrip("/") == "/progress/backfill":
                return self._send(200, _backfill(body))
            if self.path.rstrip("/") == "/progress/handover":
                return self._send(200, _handover(body))
            if self.path.rstrip("/") == "/table-event":
                # ⚡ AI-HR 表自动化回调:HR评估变约面 → 立即秒建。后台处理,先回200不阻塞飞书
                rid = body.get("record_id") or body.get("recordId") or body.get("id")
                if rid:
                    import rules
                    threading.Thread(target=rules.handle_aihr_event, args=(str(rid),), daemon=True).start()
                    log.info(f"⚡收到约面回调 record_id={rid}")
                return self._send(200, {"ok": True})
            return self._send(404, {"ok": False, "msg": "not found"})
        except Exception as e:
            log.error(f"接口异常 {self.path}: {e}")
            return self._send(500, {"ok": False, "msg": str(e)})


def start():
    """后台线程起 HTTP 服务(不阻塞主轮询)。"""
    srv = ThreadingHTTPServer(("0.0.0.0", cfg.API_PORT), _Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    log.info(f"HTTP 接口已启动 :{cfg.API_PORT} "
             f"(/progress/backfill /progress/handover /health /kb /candidate)"
             f"{'' if cfg.API_TOKEN else ' ⚠未配置 API_TOKEN,/candidate 将一律 401'}")
    return srv
