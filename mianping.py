"""面评生成：严格对齐标准样板 MB6odBgeZovnNCx3TQ4cWGaIn9e。
正文顺序：一、AI 初筛 / 二、笔试题 / 三、简历 / 四、面试评价。"""
import logging

import doubao
import standards

log = logging.getLogger("mianping")


def _h2(t):
    return {"block_type": 4, "heading2": {"elements": [{"text_run": {"content": t}}]}}


def _h3(t):
    return {"block_type": 5, "heading3": {"elements": [{"text_run": {"content": t}}]}}


def _h4(t):
    return {"block_type": 6, "heading4": {"elements": [{"text_run": {"content": t}}]}}


def _p(t):
    return {"block_type": 2, "text": {"elements": [{"text_run": {"content": t or ""}}]}}


def _source_link(url):
    if not url:
        return []
    return [{"block_type": 2, "text": {"elements": [
        {"text_run": {"content": "AI-HR 原面评："}},
        {"text_run": {"content": "查看来源文档",
                      "text_element_style": {"link": {"url": url}}}},
    ]}}]


def _bold_p(prefix, text=""):
    elements = [{"text_run": {
        "content": prefix or "",
        "text_element_style": {"bold": True},
    }}]
    if text:
        elements.append({"text_run": {"content": text}})
    return {"block_type": 2, "text": {"elements": elements}}


def _ul(t, bold_prefix=""):
    """飞书原生无序列表；不在文本里手敲 '-'、'•' 或数字。"""
    elements = []
    if bold_prefix:
        elements.append({"text_run": {
            "content": bold_prefix,
            "text_element_style": {"bold": True},
        }})
    if t:
        elements.append({"text_run": {"content": t}})
    return {"block_type": 12, "bullet": {"elements": elements}}


def _ol(t):
    """飞书原生有序列表；序号由飞书生成，不在文本中手敲。"""
    return {
        "block_type": 13,
        "ordered": {"elements": [{"text_run": {"content": t or ""}}]},
    }


def _section_list(label, items):
    """标准样板：四级标题 + 飞书原生无序列表。"""
    items = [str(x).strip() for x in (items or []) if str(x).strip()]
    if not items:
        return []
    return [_h4(label)] + [_ul(x) for x in items]


def _screen_list(label, items, empty_text):
    """AI 初筛沿用标准样例：四级标题 + 飞书原生有序列表。"""
    items = [str(x).strip() for x in (items or []) if str(x).strip()]
    if not items:
        items = [empty_text]
    return [_h4(label)] + [_ol(x) for x in items]


def _screen_fallback(reason):
    """初筛不可用时仍保留固定四节，避免面评版式随异常变化。"""
    blocks = [
        _h2("一、AI 初筛（简历-岗位匹配）"),
        _p("结论：待定 · 匹配度：待判断"),
    ]
    blocks += _screen_list(
        "硬性门槛", [], f"{reason}，硬性门槛需人工确认。"
    )
    blocks += _screen_list(
        "匹配亮点", [], f"{reason}，暂不判断岗位匹配亮点。"
    )
    blocks += _screen_list(
        "风险与缺口", [], f"{reason}，风险与缺口需人工核验。"
    )
    blocks += _screen_list(
        "面试需验证", [], "结合岗位核心要求，补充验证简历未覆盖的信息。"
    )
    return blocks


def _block_text(b):
    """取一个块的纯文本(标题块/文本块通用)。"""
    for key in (
        "heading4", "heading3", "heading2", "heading1",
        "text", "bullet", "ordered",
    ):
        if key in b:
            return "".join(e.get("text_run", {}).get("content", "") for e in b[key].get("elements", []))
    return ""


def ai_section(fs, position, fields, position_hint=""):
    """「一、AI初筛」=简历-岗位匹配检查(玄玄定的边界:只评简历上看得见的,
    不碰沟通/逻辑/临场表现等面试观察维度,也不打分——分数留给面试)。
    产出:约不约面的建议 + 给面试官的考察提示。"""
    summary = str((fields or {}).get("简历摘要", "") or "").strip()
    if not summary:
        return _screen_fallback("未读取到有效简历摘要")
    rubric = standards.rubric_for(fs, position, position_hint)
    p = (
        "你是招聘初筛官,只看简历做「约面前检查」。注意:这是简历阶段,"
        "你只能评估简历上有明确证据的东西(学历/毕业时间/年限/技能/项目经历/跳槽频率);"
        "严禁评估沟通表达、逻辑思维、临场反应等只有面试才能观察的维度,严禁打分。\n"
        f"【该岗位的用人标准(其中面试观察类维度忽略,只取简历能核对的要求)】\n{rubric or '(无专属配置,按岗位常识)'}\n"
        f"【应聘岗位】{position or '待定'}\n【候选人简历】\n{summary}\n"
        '只输出JSON:{"约面建议":"建议约面/待定/不建议","匹配度":"高/中/低",'
        '"硬性门槛":["逐项核对学历/毕业时间/年限等,写符合还是不符,一条一句"],'
        '"匹配亮点":["简历里与岗位要求对得上的证据,一条一句,最多4条"],'
        '"风险与缺口":["简历可见的风险:经历缺口/跳槽频繁/岗位不对口等,一条一句,最多3条"],'
        '"面试需验证":["简历看不出来、留给面试官当场考察的点,最多3条"]}'
    )
    try:
        e = doubao.parse_json(doubao.ask(p))
        if not isinstance(e, dict) or not e.get("约面建议") or not e.get("匹配度"):
            raise ValueError("AI 初筛缺少约面建议或匹配度")
    except Exception as error:
        log.warning("AI 初筛生成失败 position=%s: %s", position, error)
        return _screen_fallback("AI 初筛暂未生成成功")
    blocks = [
        _h2("一、AI 初筛（简历-岗位匹配）"),
        _p(f"结论：{e.get('约面建议', '')} · 匹配度：{e.get('匹配度', '')}"),
    ]
    blocks += _screen_list(
        "硬性门槛",
        e.get("硬性门槛"),
        "简历未提供足够信息核对硬性门槛，需人工确认。",
    )
    blocks += _screen_list(
        "匹配亮点",
        e.get("匹配亮点"),
        "简历中未发现可直接确认的岗位匹配亮点。",
    )
    blocks += _screen_list(
        "风险与缺口",
        e.get("风险与缺口"),
        "简历中未发现明确风险，仍需结合原件和面试核验。",
    )
    blocks += _screen_list(
        "面试需验证",
        e.get("面试需验证"),
        "结合岗位核心要求，补充验证简历未覆盖的信息。",
    )
    return blocks


def _keys(v):
    """把字段原值归一成一组可用于查表的候选键。

    为什么要它：进度表的单选字段取出来有好几种形态——'研发团队'、[{'text': '研发团队'}]、
    [{'name': ...}]、{'text': ...}，取决于调用方有没有先过 rules._cell(实际有两处没过)。
    不归一的话 str() 出来是 "[{'text': '研发团队'}]"，匹配不上任何映射键 →
    静默不归档而且不报错，几周后才会有人发现。所以在这里收口，别指望每个调用点都记得包。
    """
    out = []
    for x in (v if isinstance(v, list) else [v]):
        if isinstance(x, dict):
            x = x.get("text") or x.get("name") or ""
        s = str(x or "").strip()
        if s:
            out.append(s)
    return out


def folder_for(cfg, position, category=""):
    """面评归档目录：具体【岗位】的映射优先，其次【岗位大类】(如「研发团队」)，最后默认值。
    没配任何映射时返回 ''，即沿用旧行为(建在秒聘应用空间、不归档)。

    注意映射键要写进度表字段的真值:文件夹叫「研发」但【岗位大类】的值是「研发团队」。
    另外「HR」和「财务」同属大类「职能团队」却是两个文件夹，只能靠【岗位】级映射区分。

    映射值写 '-' = 显式不归档(留在秒聘应用空间)，用于高管等敏感岗位:
    配了兜底目录之后，没映射的岗位都会被兜进兜底目录，没法表达「这个岗位故意别归档」。
    留在应用空间是可见面最窄的落点——只有 MIANPING_MANAGERS 和显式加进去的面试官能看;
    而飞书子文件夹继承父文件夹协作者，父目录的可见范围 ⊇ 任何单个岗位文件夹，并不更私密。
    """
    mapping = getattr(cfg, "MIANPING_FOLDERS", None) or {}
    for key in _keys(position) + _keys(category):
        v = mapping.get(key)
        if v:
            return "" if v.strip().lower() in ("-", "none") else v
    return getattr(cfg, "MIANPING_FOLDER_DEFAULT", "") or ""


def generate(fs, name, position, fields, resume_data=None, resume_name="简历.pdf",
             position_hint="", editor_ids=(), editor_names=(), source_eval_url="",
             category=""):
    interviewer = "、".join(str(x).strip() for x in editor_names if str(x).strip())
    screen_blocks = ai_section(fs, position, fields, position_hint)
    blocks = screen_blocks + \
             [_h2("二、笔试题"),
              _h2("三、简历")] + _source_link(source_eval_url) + \
             [_h2("四、面试评价"),
              _h3(f"一面：{interviewer}" if interviewer else "一面："),
              _h3("二面："), _h3("三面：")]
    title = f"面试评价-{position or 'xx岗位'}-{name or 'xxx'}"
    from config import cfg
    # 未配置归档目录时不传该参数，保持与旧调用方/测试替身完全兼容
    folder = folder_for(cfg, position, category)
    did, url = fs.create_doc(title, blocks, **({"folder_token": folder} if folder else {}))

    # AI 初筛块数量会随内容变化；按结构计算，把简历文件插在「三、简历」之后。
    if resume_data:
        try:
            fs.insert_file_block(
                did, len(screen_blocks) + 2, resume_name, resume_data
            )
        except Exception as e:
            log.warning("面评文档简历嵌入失败 doc=%s file=%s: %s", did, resume_name, e)
    # 秒聘保留 owner；三位 HR 管理人可管理；对应面试官可编辑；其他人默认无权限。
    # 权限失败必须让本次生成失败，不能静默留下“组织内可编辑”的候选人敏感信息。
    from config import cfg
    failed_editors = fs.set_mianping_permissions(did, cfg.MIANPING_MANAGERS, editor_ids)
    for editor_id, error in failed_editors:
        log.warning("面评文档面试官授权失败 doc=%s interviewer=%s: %s",
                    did, editor_id, error)
    return url


def render_round_eval(e, round_name):
    """按标准样板渲染：H4 小节、原生无序列表、结论/评分维度加粗。"""
    blocks = [_bold_p(f"结论：{e.get('结论', '')}"),
              _bold_p("一句话总结：", str(e.get("一句话总结", "") or ""))]
    salary_departure = str(e.get("薪资状况及离职原因", "") or "").strip()
    if salary_departure:
        blocks.append(_p(f"薪资状况及离职原因：{salary_departure}"))
    blocks += _section_list("优势", e.get("优点"))
    blocks += _section_list("不足", e.get("缺点"))
    section_map = (
        ("基本信息", "基本信息", True),
        ("求职进展", "求职动机", False),
        ("求职期望", "求职预期", True),
        ("工作情况", "工作情况", False),
        ("个人情况", "个人情况", False),
    )
    for key, title, as_list in section_map:
        v = e.get(key, "")
        if isinstance(v, list):
            items = v
        else:
            items = [str(v or "").strip()] if str(v or "").strip() else []
        if not items:
            continue
        blocks.append(_h4(title))
        blocks.extend([_ul(x) for x in items] if as_list else [_p("；".join(items))])
    dims = e.get("分项打分") or []
    if dims:
        blocks.append(_h4(f"总分{e.get('总分', '')}分，分项评分："))
        for d in dims[:8]:
            prefix = f"{d.get('维度', '')}：{d.get('得分', '')}/{d.get('满分', '')}"
            comment = str(d.get("简评", "") or "").strip()
            blocks.append(_ul(f"\n{comment}" if comment else "", bold_prefix=prefix))
    v = str(e.get("补充判断", "") or "").strip()
    if v:
        blocks.extend([_h4("补充判断"), _p(v)])
    return blocks


def ensure_round_heading(fs, doc_id, round_name, interviewer_name=""):
    """确保旧面评文档也有原生轮次标题，返回正文插入位置和是否新建。"""
    blocks = fs.doc_blocks(doc_id)
    root = next(b for b in blocks if b["block_id"] == doc_id)
    children = root.get("children", [])
    by_id = {b["block_id"]: b for b in blocks}
    for i, cid in enumerate(children):
        t = _block_text(by_id.get(cid, {})).strip()
        if t.startswith(round_name):  # "一面：" / "一面:"
            if interviewer_name:
                expected = f"{round_name}：{interviewer_name}"
                if t != expected:
                    fs.replace_section(doc_id, i, i + 1, [_h3(expected)])
            return i + 1, False

    insert_at = len(children)
    for i, cid in enumerate(children):
        if _block_text(by_id.get(cid, {})).strip().startswith(
            ("三、面试评价", "四、面试评价")
        ):
            insert_at = i + 1
            break
    title = f"{round_name}：{interviewer_name}" if interviewer_name else f"{round_name}："
    fs.replace_section(doc_id, insert_at, insert_at, [_h3(title)])
    return insert_at + 1, True


def insert_round_eval(fs, doc_id, round_name, eval_data, interviewer_name=""):
    """把结构化面评写到原生轮次标题后；旧文档缺标题时先补标题。"""
    idx, created = ensure_round_heading(
        fs, doc_id, round_name, interviewer_name
    )
    new_blocks = render_round_eval(eval_data, round_name)[:50]
    fs.replace_section(doc_id, idx, idx, new_blocks)  # start==end → 纯插入
    if created:
        return f"新建「{round_name}」标题后"
    return f"「{round_name}」之后"


def round_has_eval(fs, doc_id, round_name):
    """轮次区域出现标准面评标记时，视为已经生成过面评。

    面试官可能先在一面区域记基本信息、求职进展等原始笔记；这些内容需要保留，
    但不能因此阻止 AI 面评生成。标准面评和旧人工结论都以「结论：」开头，
    用这个稳定标记做幂等判断。
    """
    blocks = fs.doc_blocks(doc_id)
    root = next(b for b in blocks if b["block_id"] == doc_id)
    children = root.get("children", [])
    by_id = {b["block_id"]: b for b in blocks}

    def is_eval_marker(text):
        normalized = text.strip().replace(":", "：")
        return normalized.startswith("结论：")

    started = False
    for block_id in children:
        block = by_id.get(block_id, {})
        text = _block_text(block).strip()
        if not started:
            if text.startswith(round_name):
                started = True
            continue
        if text.startswith(("一面", "二面", "三面")):
            return False
        if is_eval_marker(text):
            return True
    # 旧模板没有「一面」标题，人工内容直接写在「三、面试评价」后。
    # 这种文档也必须视为已有一面，否则会在人工结论后再追加一套相互冲突的 AI 面评。
    in_eval_section = False
    for block_id in children:
        block = by_id.get(block_id, {})
        text = _block_text(block).strip()
        if not in_eval_section:
            if text.startswith("三、面试评价"):
                in_eval_section = True
            continue
        if text.startswith(("一面", "二面", "三面")):
            return False
        if is_eval_marker(text):
            return True
    return False


def resync(fs, doc_id, name, position, fields, position_hint="",
           interviewer_name="", current_title=""):
    """后补岗位/面试官后，只同步标题元数据，不动简历和面评正文。"""
    changed = []
    expected_title = f"面试评价-{position}-{name}"
    title = current_title or fs.get_doc_title(doc_id)
    if title != expected_title:
        fs.update_doc_title(doc_id, expected_title)
        changed.append("title")

    expected_round = f"一面：{interviewer_name}"
    blocks = fs.doc_blocks(doc_id)
    root = next(b for b in blocks if b["block_id"] == doc_id)
    children = root.get("children", [])
    by_id = {b["block_id"]: b for b in blocks}
    for index, block_id in enumerate(children):
        text = _block_text(by_id.get(block_id, {}))
        if text.startswith("一面："):
            if text != expected_round:
                fs.replace_section(
                    doc_id, index, index + 1, [_h3(expected_round)])
                changed.append("interviewer")
            break
    return changed
