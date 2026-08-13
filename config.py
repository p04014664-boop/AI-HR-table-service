"""运行时配置：全部从环境变量读，密钥绝不写进代码/仓库。"""
import os


def _bool(v, default=False):
    if v is None:
        return default
    return str(v).lower() in ("1", "true", "yes", "on")


def _kv(s):
    """解析「键=值,键=值」为 dict(用于岗位大类/岗位 → 文件夹 token 映射)。空值忽略。"""
    out = {}
    for pair in str(s or "").split(","):
        if "=" not in pair:
            continue
        k, v = pair.split("=", 1)
        k, v = k.strip(), v.strip()
        if k and v:
            out[k] = v
    return out


class Config:
    # 构建元数据：仅用于 /health 核对线上实际镜像，不包含配置或密钥。
    APP_VERSION = os.environ.get("APP_VERSION", "0.1.0")
    GIT_COMMIT = os.environ.get("GIT_COMMIT", "unknown")
    BUILD_TIME = os.environ.get("BUILD_TIME", "unknown")

    # 飞书应用身份（句子秒聘）—— 上线用这个，绝不用任何人的 CLI/登录
    FEISHU_APP_ID = os.environ.get("FEISHU_APP_ID", "")
    FEISHU_APP_SECRET = os.environ.get("FEISHU_APP_SECRET", "")

    # 火山方舟 / 豆包（应用级 key）——网关没配 key 时的回退
    ARK_API_KEY = os.environ.get("ARK_API_KEY", "")
    ARK_MODEL = os.environ.get("ARK_MODEL", "doubao-seed-2-0-lite-260428")

    # 大模型网关（句子内部 OpenAI 兼容代理，与触达统一）。配了 LLM_KEY 就走网关 gpt-4o(文字+看图)，
    # 没配则回退火山豆包(ARK_*)。宏佳已在 aihr-table .env 配 LLM_KEY。
    # ⚠️网关地址只有 host:port、不带路径，POST 时要自己拼 /v1/chat/completions(直打根路径 404)。
    LLM_BASE = os.environ.get("LLM_PROXY_ENDPOINT", "http://jz-openai-proxy.juzibot.com:2222")
    LLM_KEY = os.environ.get("LLM_KEY", "")
    LLM_MODEL = os.environ.get("LLM_MODEL", "gpt-4o")

    # AI-HR 来源表（深澜）
    AIHR_APP = os.environ.get("AIHR_APP_TOKEN", "H4NTbtLkia9z3fsO0c7cWDWNnod")
    AIHR_TABLE = os.environ.get("AIHR_TABLE_ID", "tblTSVXwu1onvPMa")

    # 招聘进度表：默认指向【测试表】(句子秒聘已可读写)。
    # 真进度表授权给句子秒聘后，把这两个环境变量改成：
    #   PROG_APP_TOKEN=JUCZbMNaSaoviosYIsjcRKcynKc  PROG_TABLE_ID=tblBedUZDTl2PASn
    PROG_APP = os.environ.get("PROG_APP_TOKEN", "WzXpbCdYgaZDk0s7dSiczy20nnc")
    PROG_TABLE = os.environ.get("PROG_TABLE_ID", "tblVRrAmRPtQsY1L")

    # 触达服务（宏佳）
    REACH_URL = os.environ.get("REACH_SERVICE_URL", "http://ai-hr.juzibot.com")

    # 触达前置校验缺信息时,去这个群@相关人提醒(默认=句子秒聘群)
    REMIND_CHAT_ID = os.environ.get("REMIND_CHAT_ID", "oc_8f33f2eb5afd3efb810ed338d995cf3f")

    # 面评文档权限：秒聘保留 owner；HR 管理人拥有可管理权限；对应面试官仅可编辑。
    # 这里必须使用「句子秒聘」应用命名空间下的 open_id；可用逗号分隔环境变量覆盖。
    MIANPING_MANAGERS = tuple(
        x.strip() for x in os.environ.get(
            "MIANPING_MANAGERS",
            "ou_146bdcf93605195ad5cfc7178e276618,"
            "ou_5f7adcf09aed1d7a7b4d6b2ee896c6d9,"
            "ou_e0189866c0cea23f79a0b0bc07a65ca5,"
            "ou_ddfc2193b4cfb2ad09a653f7d3b99e50",
        ).split(",") if x.strip()
    )

    # 面评文档归档：岗位/岗位大类 → 飞书文件夹 token，形如「研发=Tzxp...,后端工程师=xxxx」。
    # 具体【岗位】优先，其次【岗位大类】，都没配则用 MIANPING_FOLDER_DEFAULT；全空=沿用旧行为
    # (建在秒聘应用自己的空间，不归档)。归档失败只告警，不影响面评生成和权限设置。
    # ⚠归档目标文件夹必须把「句子秒聘」应用加为协作者(可编辑)，否则 move 会被拒。
    MIANPING_FOLDERS = _kv(os.environ.get("MIANPING_FOLDERS", ""))
    MIANPING_FOLDER_DEFAULT = os.environ.get("MIANPING_FOLDER_DEFAULT", "").strip()

    # 对外 HTTP 接口端口(触达服务回调 /progress/backfill /progress/handover)
    API_PORT = int(os.environ.get("API_PORT", "8090"))

    # 候选人FAQ知识库数据表(同 PROG_APP 这个 base;/kb 接口实时读它喂给触达对话)
    KB_TABLE = os.environ.get("KB_TABLE_ID", "tblogUqdG4hxuZ9f")

    POLL_INTERVAL = int(os.environ.get("POLL_INTERVAL_SEC", "120"))
    # HR 手工贴逐字稿后单独检查，不再排在自动搜索妙记的慢任务后面。
    EVAL_INTERVAL = int(os.environ.get("EVAL_INTERVAL_SEC", "15"))
    # 慢循环间隔:手动简历/岗位校正/改期/面评这些不需要秒级,拉全表遍历,默认60秒一轮
    SLOW_INTERVAL = int(os.environ.get("SLOW_INTERVAL_SEC", "60"))
    # DRY_RUN=true 只识别打日志、不真写表/不真触达。切生产前务必先演练。
    DRY_RUN = _bool(os.environ.get("DRY_RUN", "true"), True)
    # 单轮最多处理几个（0=不限）。演练时可设小一点。
    MAX_PER_CYCLE = int(os.environ.get("MAX_PER_CYCLE", "0"))
    # 幂等状态文件（去重）。容器部署要挂卷持久化，否则重建会丢。
    STATE_FILE = os.environ.get("STATE_FILE", "data/state.json")


cfg = Config()
