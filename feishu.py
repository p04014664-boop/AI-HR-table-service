"""飞书客户端：应用身份(tenant_access_token)。多维表格读写删 + 附件上传下载。"""
import logging
import time
import requests
from config import cfg

BASE = "https://open.feishu.cn/open-apis"
log = logging.getLogger("feishu")


class Feishu:
    def __init__(self):
        self._tok = None
        self._exp = 0

    def token(self):
        if self._tok and time.time() < self._exp - 120:
            return self._tok
        r = requests.post(
            f"{BASE}/auth/v3/tenant_access_token/internal",
            json={"app_id": cfg.FEISHU_APP_ID, "app_secret": cfg.FEISHU_APP_SECRET},
            timeout=20,
        ).json()
        if "tenant_access_token" not in r:
            raise RuntimeError(f"取 token 失败: {r}")
        self._tok = r["tenant_access_token"]
        self._exp = time.time() + r.get("expire", 7000)
        return self._tok

    def _h(self):
        return {"Authorization": f"Bearer {self.token()}", "Content-Type": "application/json"}

    def list_records(self, app, table, automatic_fields=False):
        out, pt = [], None
        while True:
            params = {"page_size": 500}
            if automatic_fields:
                params["automatic_fields"] = "true"
                params["user_id_type"] = "open_id"
            if pt:
                params["page_token"] = pt
            r = {"code": -1}
            for _ in range(5):  # 大表分页偶发 1254607 Data not ready / 限流,重试
                r = requests.get(
                    f"{BASE}/bitable/v1/apps/{app}/tables/{table}/records",
                    headers=self._h(), params=params, timeout=40,
                ).json()
                if r.get("code") == 0:
                    break
                if r.get("code") in (1254607, 1254291) or "not ready" in str(r.get("msg", "")).lower():
                    time.sleep(2)
                    continue
                break  # 其他错误不重试
            if r.get("code") != 0:
                raise RuntimeError(f"list_records {app}: {r.get('code')} {r.get('msg')}")
            out += r["data"].get("items", [])
            pt = r["data"].get("page_token")
            if not r["data"].get("has_more"):
                break
        return out

    def get_record(self, app, table, rid, automatic=False, text_field_as_array=False):
        """按 record_id 直查单条(比全表扫快两个量级)。automatic=True 带自动字段(last_modified_by 等)。不存在/失败返回 None。"""
        params = {"automatic_fields": "true", "user_id_type": "open_id"} if automatic else {}
        if text_field_as_array:
            params["text_field_as_array"] = "true"
        for _ in range(3):  # 偶发超时/Data not ready 重试
            try:
                r = requests.get(f"{BASE}/bitable/v1/apps/{app}/tables/{table}/records/{rid}",
                                 headers=self._h(), params=params, timeout=25).json()
            except requests.exceptions.RequestException:
                time.sleep(1.5); continue
            if r.get("code") == 0:
                return r["data"]["record"]
            if r.get("code") in (1254607, 1254291) or "not ready" in str(r.get("msg", "")).lower():
                time.sleep(1.5); continue
            return None
        return None

    def search_records(self, app, table, field, operator, value, limit=500):
        """条件搜索(如 HR评估 is 约面 / 联系方式 contains 手机号)，服务端过滤，不拉全表。
        自动翻页,最多取 limit 条。注意:search 接口不返回自动字段(last_modified_by),要它用 get_record(automatic=True)。"""
        out, pt = [], None
        while True:
            params = {"page_size": min(limit, 500)}
            if pt:
                params["page_token"] = pt
            r = {"code": -1}
            for _ in range(4):  # 偶发超时/Data not ready 重试
                try:
                    r = requests.post(
                        f"{BASE}/bitable/v1/apps/{app}/tables/{table}/records/search",
                        headers=self._h(), params=params,
                        json={"filter": {"conjunction": "and",
                                         "conditions": [{"field_name": field, "operator": operator, "value": [value]}]}},
                        timeout=30,
                    ).json()
                except requests.exceptions.RequestException:
                    time.sleep(2); continue
                if r.get("code") == 0:
                    break
                if r.get("code") in (1254607, 1254291) or "not ready" in str(r.get("msg", "")).lower():
                    time.sleep(2); continue
                break
            if r.get("code") != 0:
                return out
            out += r["data"].get("items", [])
            pt = r["data"].get("page_token")
            if not r["data"].get("has_more") or len(out) >= limit:
                break
        return out

    def create_record(self, app, table, fields):
        r = requests.post(
            f"{BASE}/bitable/v1/apps/{app}/tables/{table}/records",
            headers=self._h(), json={"fields": fields}, timeout=40,
        ).json()
        if r.get("code") != 0:
            raise RuntimeError(f"create: {r.get('code')} {r.get('msg')}")
        return r["data"]["record"]["record_id"]

    def update_record(self, app, table, rid, fields):
        r = requests.put(
            f"{BASE}/bitable/v1/apps/{app}/tables/{table}/records/{rid}",
            headers=self._h(), json={"fields": fields}, timeout=40,
        ).json()
        if r.get("code") != 0:
            raise RuntimeError(f"update: {r.get('code')} {r.get('msg')}")
        return r["data"]["record"]

    def delete_record(self, app, table, rid):
        r = requests.delete(
            f"{BASE}/bitable/v1/apps/{app}/tables/{table}/records/{rid}",
            headers=self._h(), timeout=30,
        ).json()
        return r.get("code") == 0

    def list_fields(self, app, table):
        r = requests.get(
            f"{BASE}/bitable/v1/apps/{app}/tables/{table}/fields",
            headers=self._h(), params={"page_size": 100}, timeout=30,
        ).json()
        if r.get("code") != 0:
            raise RuntimeError(f"list_fields: {r.get('code')} {r.get('msg')}")
        return r["data"]["items"]

    def field_options(self, app, table, name):
        for it in self.list_fields(app, table):
            if it["field_name"] == name:
                return [o["name"] for o in (it.get("property") or {}).get("options", [])]
        return []

    def download_media(self, file_token):
        r = requests.get(
            f"{BASE}/drive/v1/medias/{file_token}/download",
            headers={"Authorization": f"Bearer {self.token()}"}, timeout=60,
        )
        r.raise_for_status()
        return r.content

    def download_attachment(self, att):
        """下载附件字节。开了高级权限的表(如真进度表)要用附件对象里的 url 字段+令牌下，
        否则回退到 file_token 的 medias/download。att = 记录里附件字段的一个元素。"""
        url = att.get("url")
        if url:
            r = requests.get(url, headers={"Authorization": f"Bearer {self.token()}"}, timeout=60)
            if r.status_code == 200:
                return r.content
        return self.download_media(att["file_token"])

    def wiki_obj_token(self, node_token):
        """wiki 节点 token → 实际文档 obj_token(wiki 链接读内容要先换)。"""
        r = requests.get(f"{BASE}/wiki/v2/spaces/get_node", headers=self._h(),
                         params={"token": node_token}, timeout=20).json()
        if r.get("code") != 0:
            raise RuntimeError(f"wiki_node: {r.get('code')} {r.get('msg')}")
        return r["data"]["node"]["obj_token"]

    def read_doc_content(self, doc_id):
        """读一篇 docx 的纯文本内容。"""
        r = requests.get(f"{BASE}/docx/v1/documents/{doc_id}/raw_content",
                         headers=self._h(), timeout=30).json()
        if r.get("code") != 0:
            raise RuntimeError(f"read_doc: {r.get('code')} {r.get('msg')}")
        return r["data"]["content"]

    def doc_title(self, doc_id):
        """读取 docx 标题，用于逐字稿归属校验。"""
        r = requests.get(f"{BASE}/docx/v1/documents/{doc_id}",
                         headers=self._h(), timeout=20).json()
        if r.get("code") != 0:
            raise RuntimeError(f"doc_title: {r.get('code')} {r.get('msg')}")
        return r["data"]["document"].get("title", "")

    def move_file(self, file_token, folder_token, file_type="docx"):
        """把云文档移到指定文件夹。需要应用对该文件夹有编辑权限(把秒聘加为文件夹协作者)。"""
        r = requests.post(
            f"{BASE}/drive/v1/files/{file_token}/move",
            headers=self._h(),
            json={"type": file_type, "folder_token": folder_token}, timeout=30,
        ).json()
        if r.get("code") != 0:
            raise RuntimeError(f"move_file({file_token}→{folder_token}): {r.get('code')} {r.get('msg')}")
        return True

    def create_doc(self, title, blocks, folder_token=""):
        """创建一篇 docx 文档并写入内容块，返回 (document_id, url)。blocks 见 docx 块结构。

        folder_token 指定归档目录，直接一步建进去(2026-08-10 实测：秒聘被加为该文件夹
        协作者·可编辑后可直接指定，文档不会先落在应用空间)。
        若该文件夹没给应用权限，则退回「建在应用空间 + 尝试 move」，两步都失败也只告警：
        面评必须照样生成，不能因为归档问题丢掉候选人评价。
        """
        body = {"title": title}
        if folder_token:
            body["folder_token"] = folder_token
        r = requests.post(f"{BASE}/docx/v1/documents", headers=self._h(),
                          json=body, timeout=30).json()
        if r.get("code") != 0 and folder_token:
            log.warning("面评直接建到文件夹 %s 失败(%s %s)，退回建在应用空间后尝试归档",
                        folder_token, r.get("code"), r.get("msg"))
            r = requests.post(f"{BASE}/docx/v1/documents", headers=self._h(),
                              json={"title": title}, timeout=30).json()
            if r.get("code") == 0:
                try:
                    self.move_file(r["data"]["document"]["document_id"], folder_token)
                except Exception as e:
                    log.warning("面评归档到文件夹 %s 失败(文档已建，待补应用权限): %s",
                                folder_token, e)
        if r.get("code") != 0:
            raise RuntimeError(f"create_doc: {r.get('code')} {r.get('msg')}")
        did = r["data"]["document"]["document_id"]
        if blocks:
            w = requests.post(f"{BASE}/docx/v1/documents/{did}/blocks/{did}/children",
                              headers=self._h(), json={"index": 0, "children": blocks}, timeout=30).json()
            if w.get("code") != 0:
                raise RuntimeError(f"写块失败: {w.get('code')} {w.get('msg')}")
        return did, f"https://juzihudong.feishu.cn/docx/{did}"

    def insert_file_block(self, doc_id, index, filename, data):
        """在文档 index 处插入一个文件块并上传文件(用于把原始简历嵌进面评)。"""
        body = {"index": index, "children": [{"block_type": 23, "file": {"token": ""}}]}
        r = requests.post(f"{BASE}/docx/v1/documents/{doc_id}/blocks/{doc_id}/children",
                          headers=self._h(), json=body, timeout=30).json()
        if r.get("code") != 0:
            raise RuntimeError(f"建文件块: {r.get('code')} {r.get('msg')}")
        view = [b for b in r["data"]["children"] if b.get("block_type") == 33][0]
        fbid = view["children"][0]  # 视图块的子块才是真正的文件块
        up = requests.post(f"{BASE}/drive/v1/medias/upload_all",
                           headers={"Authorization": f"Bearer {self.token()}"},
                           data={"file_name": filename, "parent_type": "docx_file",
                                 "parent_node": fbid, "size": str(len(data))},
                           files={"file": (filename, data, "application/pdf")}, timeout=90).json()
        if up.get("code") != 0:
            raise RuntimeError(f"上传文件: {up.get('code')} {up.get('msg')}")
        requests.patch(f"{BASE}/docx/v1/documents/{doc_id}/blocks/{fbid}",
                       headers=self._h(), json={"replace_file": {"token": up["data"]["file_token"]}}, timeout=30)

    def get_doc_title(self, doc_id):
        r = requests.get(f"{BASE}/docx/v1/documents/{doc_id}", headers=self._h(), timeout=30).json()
        if r.get("code") != 0:
            raise RuntimeError(f"get_doc: {r.get('code')} {r.get('msg')}")
        return r["data"]["document"]["title"]

    def update_doc_title(self, doc_id, title):
        """改 docx 标题 = 改根页面块的文本。"""
        r = requests.patch(f"{BASE}/docx/v1/documents/{doc_id}/blocks/{doc_id}",
                           headers=self._h(),
                           json={"update_text_elements": {"elements": [{"text_run": {"content": title}}]}},
                           timeout=30).json()
        if r.get("code") != 0:
            raise RuntimeError(f"改标题: {r.get('code')} {r.get('msg')}")

    def doc_blocks(self, doc_id):
        """列出文档全部块(含根页面块)。"""
        out, pt = [], None
        while True:
            params = {"page_size": 500, "document_revision_id": -1}
            if pt:
                params["page_token"] = pt
            r = requests.get(f"{BASE}/docx/v1/documents/{doc_id}/blocks",
                             headers=self._h(), params=params, timeout=30).json()
            if r.get("code") != 0:
                raise RuntimeError(f"doc_blocks: {r.get('code')} {r.get('msg')}")
            out += r["data"].get("items", [])
            pt = r["data"].get("page_token")
            if not r["data"].get("has_more"):
                break
        return out

    def replace_section(self, doc_id, start_index, end_index, new_blocks):
        """把根节点 children 的 [start,end) 区间整段换成 new_blocks(用于重写面评的AI初筛节)。
        start==end 时是纯插入,不做删除。"""
        if end_index > start_index:
            r = requests.delete(f"{BASE}/docx/v1/documents/{doc_id}/blocks/{doc_id}/children/batch_delete",
                                headers=self._h(),
                                json={"start_index": start_index, "end_index": end_index}, timeout=30).json()
            if r.get("code") != 0:
                raise RuntimeError(f"删节: {r.get('code')} {r.get('msg')}")
        w = requests.post(f"{BASE}/docx/v1/documents/{doc_id}/blocks/{doc_id}/children",
                          headers=self._h(),
                          json={"index": start_index, "children": new_blocks}, timeout=30).json()
        if w.get("code") != 0:
            raise RuntimeError(f"插节: {w.get('code')} {w.get('msg')}")

    def send_group_text(self, chat_id, text):
        """以本应用机器人身份往群里发文本(支持 <at user_id=\"ou_xxx\"></at> @人)。"""
        import json as _json
        r = requests.post(
            f"{BASE}/im/v1/messages", params={"receive_id_type": "chat_id"},
            headers=self._h(),
            json={"receive_id": chat_id, "msg_type": "text",
                  "content": _json.dumps({"text": text})}, timeout=20,
        ).json()
        if r.get("code") != 0:
            raise RuntimeError(f"发群消息: {r.get('code')} {r.get('msg')}")

    def add_doc_member(self, doc_id, member_id, perm):
        """给应用拥有的 docx 增加指定协作者。管理人和面试官均使用秒聘应用命名空间的 open_id。"""
        member_type = "email" if "@" in member_id else "openid"
        r = requests.post(
            f"{BASE}/drive/v1/permissions/{doc_id}/members",
            headers=self._h(), params={"type": "docx", "need_notification": "false"},
            json={"member_type": member_type, "member_id": member_id,
                  "perm": perm, "type": "user"}, timeout=30,
        ).json()
        if r.get("code") != 0:
            raise RuntimeError(f"加文档协作者({member_id}/{perm}): {r.get('code')} {r.get('msg')}")
        return True

    def set_mianping_permissions(self, doc_id, manager_ids=(), editor_ids=()):
        """面评最小权限：指定 HR 可管理、对应面试官可编辑，关闭组织内链接共享。

        顺序必须先加人、再关公开链接；任何加人失败都不收紧，避免把 HR 锁在文档外。
        """
        managers = tuple(dict.fromkeys(x for x in manager_ids if x))
        editors = tuple(dict.fromkeys(x for x in editor_ids if x and x not in managers))
        for member_id in managers:
            self.add_doc_member(doc_id, member_id, "full_access")
        failed_editors = []
        for member_id in editors:
            try:
                self.add_doc_member(doc_id, member_id, "edit")
            except Exception as e:
                failed_editors.append((member_id, str(e)))
        r = requests.patch(
            f"{BASE}/drive/v1/permissions/{doc_id}/public",
            headers=self._h(), params={"type": "docx"},
            json={"link_share_entity": "closed", "external_access": False,
                  "invite_external": False, "share_entity": "only_full_access",
                  # security_entity 管「谁能复制/导出/打印」，三档:
                  #   anyone_can_view  能看的人都能复制  ← 用这档
                  #   anyone_can_edit  只有能编辑的人能复制
                  #   only_full_access 只有管理员能复制
                  # 别再往回调档:秒聘只给管理员 full_access、面试官 edit，其他同事是靠
                  # 文件夹继承来的「可阅读」。调成 anyone_can_edit 的话这些人一律复制不了,
                  # 症状是线上两次报障的「除了管理员都不能复制粘贴」——8/06 那次修复
                  # 从 only_full_access 往上调,停在 anyone_can_edit 上,等于没修好。
                  # 2025 年那批老面评一直是 anyone_can_view、一直能复制，对齐它。
                  # 可见范围本身由协作者+文件夹继承控制，这档只管「看到之后能不能复制」，
                  # 放开它不会让多一个人看到文档;link_share 仍是 closed，不产生公开链接。
                  "security_entity": "anyone_can_view"}, timeout=30,
        ).json()
        if r.get("code") != 0:
            raise RuntimeError(f"收紧面评权限: {r.get('code')} {r.get('msg')}")
        return failed_editors

    def upload_media(self, filename, data, parent_node):
        """上传文件到某个多维表格(bitable_file)，返回 file_token，可写进附件字段。"""
        r = requests.post(
            f"{BASE}/drive/v1/medias/upload_all",
            headers={"Authorization": f"Bearer {self.token()}"},
            data={"file_name": filename, "parent_type": "bitable_file",
                  "parent_node": parent_node, "size": str(len(data))},
            files={"file": (filename, data, "application/octet-stream")},
            timeout=90,
        ).json()
        if r.get("code") != 0:
            raise RuntimeError(f"upload: {r.get('code')} {r.get('msg')}")
        return r["data"]["file_token"]
