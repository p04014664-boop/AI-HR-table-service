## 🔁 协作流程（2026-07-23 起）

表格服务改动一律走 PR：玄玄开 PR（base=main，不直接 push main）→ 发秒聘开发群 @宏佳 → 自动 review（通过则自动合并）→ 由宏佳侧统一部署（deploy.sh：备份 → main 纯净快照 rsync → docker build → 换容器 → 健康检查，失败自动回滚）。部署后 commit 会写入 /opt/aihr-table-service/.deployed_commit，可随时核对线上版本。

# HANDOFF · 句子秒聘表格管理服务

给接手同事/另一个工具。看这份 + `PRODUCT.md` + `README.md` 就能接。

## 🟡 线上版本可见 · 待 PR 审核（2026-08-13·周子杰 Codex）

- `/health` 新增公开且非敏感的 `version`、`git_commit`、`build_time`；保留既有 `dry_run`，便于确认容器实际运行镜像。
- Docker 构建支持同名 build args。部署时应传入当前提交和 UTC 构建时间；未传时返回默认版本或 `unknown`，不会改变服务行为。
- 本地 `py_compile` 与 `unittest discover` 96/96 通过；待 PR 审核。部署后用 `GET /health` 核对提交号，异常时回滚到上一镜像即可。

## 🟡 PR 自动检查 · 两个 PR 已提交，待香蕉大王审核（2026-08-12·周子杰 Codex）

- 主需求文档 revision 153 第五节把「PR 自动检查」列为 P1 待开发；本轮选定该项，不触达候选人、不修改飞书 Base、不读取生产配置。
- 表格服务 PR #27：`https://github.com/p04014664-boop/AI-HR-table-service/pull/27`。分支 `feat/pr-auto-checks`，提交 `aac1ca3`、`55dffe1`：新增 `.github/workflows/ci.yml`，PR 和 `main` 推送时使用 Python 3.11，依次安装 `requirements.txt`、编译全部受 Git 跟踪的 Python 文件、运行全部 `unittest`。
- 触达服务 PR #10：`https://github.com/JhjInsist/AI-HR/pull/10`。分支 `feat/pr-auto-checks`，提交 `d9ec991`：新增 `.github/workflows/ci.yml`，PR 和 `master` 推送时使用 Node.js 20，执行 `npm ci` 和 `npm run test:regression`（含 NestJS 构建）。
- 本地隔离验证：表格服务 `py_compile` 通过、95/95 测试通过；触达服务从 Node.js 官方发布包校验 SHA-256 后运行，NestJS 构建通过、57/57 回归通过；两份 YAML 均通过解析与 `git diff --check`。
- GitHub Actions 隔离验证也已通过：触达服务运行 `31590545824` 的依赖安装、构建和回归步骤全部成功；表格服务运行 `31590559616` 的依赖安装、编译和测试步骤全部成功。首次引入工作流时 GitHub 不会用 PR 分支中新出现的工作流检查该 PR，因此在两个 fork 的临时分支运行同一工作流，并把证据评论到对应 PR。
- 已知风险：首次上 GitHub Actions 后仍需确认仓库 Actions 权限、当前 action 主版本和依赖缓存行为；测试只覆盖本地 mock/回归，不代替飞书、秒回、Mongo 或真实候选人链路。
- 回滚：两个仓库分别回退新增工作流提交，或在未合并前关闭 PR；不涉及数据迁移、环境变量、部署和生产回滚。
- 当前状态：两个 PR 均为 Open，未合并、未部署。下一步由香蕉大王审核；合并后观察原仓库主分支首次 CI，再决定是否把检查设为分支保护必选项。
- 飞书主需求文档尚未回写。按权限边界，拟在第五节把「PR 自动检查」改为「待验收」，附两个 PR、测试结果、风险与回滚；需香蕉大王明确确认后才能写入并回读 revision。当前 revision 仍为 153。

## 🔴 AI 初筛恢复为面评第一段 · 已真实验证，待玄玄验收（2026-07-30·Codex）

- 李佳芮认可 AI 初筛价值；新面评固定顺序改为：一、AI 初筛（简历-岗位匹配）→ 二、笔试题 → 三、简历 → 四、面试评价。
- 复用已有 `ai_section()`，所有 `mianping.generate()` 入口共用；只看简历+岗位标准，不评沟通/逻辑/临场、不打面试分。四小节固定存在，使用 H4 + 飞书原生有序列表；无简历时不调模型、不编造。
- 本地与 Python 3.11 打包镜像均 58/58 PASS，`py_compile`、diff check PASS。
- 真实 3085 PDF + 真实岗位标准/模型/飞书生成预览：`MYnLdc1Npo5U6GxmOBIcJzdsnIe`，H2 顺序正确、四小节齐、原生有序列表 11 条、PDF 插入正确、一面杨斯惠、空一面不误判；链接分享关闭，三位 HR 为管理权限。
- 第一次真实生成因模型返回空风险数组而缺「风险与缺口」，测试失败且文档已删；已改为四段固定存在，第二次通过。另做下游临时文档：后补面试官、写一面、幂等和权限均通过并清理。
- 报告：`docs/AI初筛首段-测试报告.md`。当前只影响未来新建文档，不迁移历史；Draft PR#20，未部署。

## 🔴 3085 不出面评 · 两道根因已修复验证，待玄玄确认部署（2026-07-29·Codex）

- 生产不是没监听：规则⑨持续收到 3085，但招聘表姓名“王阳 2年”和逐字稿“王阳”不一致，被全名归属校验反复拒绝。2190 条中同类脏姓名共 2 条：3067 刘轩博、3085 王阳。
- 第一层修复：AI-HR 入口剥离明确工作年限；旧记录在触达、逐字稿搜索、归属校验和面评生成时统一兼容；标题改为完整边界匹配，王阳不命中王阳阳。
- 生产只读演练又抓到第二层：3085 面评文档已有面试官手记但无结论，旧逻辑把“任何正文”都当成已有面评。现改为只有“结论：”才判已评；AI 面评纯插入到一面标题后，原手记不覆盖。
- 验证：本地与 Docker 均 53/53 PASS，`py_compile`、`git diff --check` 通过；生产权限+生产状态副本+真实 2190 条全表 `DRY_RUN=true` 仅王阳进入准备生成分支。7/30 又用测试 Base + 临时文档执行 `DRY_RUN=false` 真实闭环：首次生成 1、第二次 0、模型只调 1 次、分数错误 0、结论块 1、手记保留且 AI 在前；测试记录/文档删除并由独立进程复查均不存在，生产容器 running/restart 0/health 200。
- Draft PR#20 `b435b59`：https://github.com/p04014664-boop/AI-HR-table-service/pull/20 ；报告 `docs/3085姓名年限与面评笔记误判-测试报告.md`。当前待玄玄验收、未部署；上线后 3085 自动处理，并一次性清理 3067/3085 的表内姓名与面评标题。

## 🔴 逐字稿历史回扫事故 · 已修复验证，待玄玄确认 PR/部署与清理（2026-07-29·Codex）

- PR#14 恢复文档卡片 URL 后没有迁移旧状态；同一文档带/不带 `?from=from_copylink` 又被当成不同链接，历史逐字稿被误判成新任务。规则⑨同步回扫持续约 2 小时，新放的 3072/3087/3081/3082 被堵住。
- 生产影响：26 份历史面评被写入内容；截至 16:56，54 人写权限失败 216 次、72 人读取失败 288 次。只读逐份回查确认 25 份出现新旧两套结论，1 份原无旧结论、现多一套；尚未清理。
- 修复分支 `fix/transcript-queue-backlog`：按 doc token 幂等；以 PR#14 生产启动毫秒 `1785307586000` 做一次性存量迁移；记录未变化时走缓存；面评独立 15 秒轮询；自动妙记搜索每轮 1 人并轮转。
- 验证：39/39；`py_compile`、`git diff --check` 通过；生产 2188 条只读迁移演算仅保留上述 4 条；生产权限+生产状态副本 `DRY_RUN=true` 演练 4 条全部进入准备生成分支，未改表/文档。
- 详细证据：`docs/逐字稿历史回扫事故-修复与测试报告.md`。当前未提 PR、未部署；生产仍是 `24ebc3a`。玄玄未回复“停”，因此未擅自暂停整个表格服务。

## 🔴 逐字稿·「轻路(app 自动读)」已被证伪,全自动只能走 A(用户 OAuth)（2026-07-23·实测定论）
**⚠️⚠️ 纠错(别再走轻路)**:先前记的"app 身份自动抓妙记文字记录=轻路已验证"是**误判**,当轮就在服务器测死了。经过:先误按 B(半自动)做→香蕉大王要全自动→我提出"app 直接抓文字记录 docx、省掉 OAuth"的轻路,一度以为验证通过,实为假阳性。
**真相(app 身份 docker exec 实测,香蕉大王授权 SSH)**:
- ❌ **飞书把 app(机器人)当"非组织成员"**:「组织内可见」只对**人**开放、不对 app 开放。香蕉大王把一篇**真人**妙记设成组织可见后,app 仍**搜不到**它的文字记录、minutes 接口仍 `2091005 permission deny`。
- ❌ **之前"能读的那篇文字记录"是假证据**:`文字记录:线上面试-HR-张玄玄(E2E测试勿删)` (H6L7...) 的 **owner_id=ou_e1b139a3b774f69bf55815eb83fb3b8c=秒聘 app 自己的 bot open_id**(bot/v3/info 确认 name=秒聘)。app 能读它是因为**读自己建的文件**,不是因为组织可见。
- ✅ **app 只能读**:①自己建的文档(面评文档 owner 全是这个 bot open_id)②被**单独分享给秒聘 app**的文档(面评Prompt Nsgbw1j1 能读=当初特意分享给了 app,非靠组织可见)。
- **规律**:app 读文档 = 自己 owner 或显式协作者;**「组织内可见」≠ app 可读**。
**定论**:**app 自动读人拥有的妙记/文字记录 = 平台堵死,无解**。真正的全自动**必须用用户身份**——HR 账号是组织成员,用它的 token 才能读组织内可见的妙记。**即图里 A**:①妙记默认组织可见(对未来所有面试生效,不是一篇篇改)②一个 HR/服务账号 OAuth 授权一次拿用户 token③写"用户 token 读妙记+token 刷新"逻辑+联调。是**正经小工程**。**香蕉大王已拍板:现在就做 A**。
**✅ A 地基已用真实数据验证(2026-07-23,句子局长用户 token 实测)**:用户身份 ①搜"文字记录 线上面试"返回 **251 条含真实妙记**(app 只搜到自己建的那 1 篇)②`feishu doc fetch` **读出真实逐字稿**`文字记录:线上面试-AI管培生-杨淑丽`(@杨淑丽/@李佳芮 带时间戳全文 31.7KB)。→ 用户身份"搜+读真实妙记文字记录"实证可行,A 地基是实的。**句子局长(cli_a969ff... ou_412fbf...=香蕉大王个人身份)只是验证代理,不能当生产 reader(个人登录, 违玄玄铁律)——生产要专用服务账号 OAuth。** 其 scope 含 minutes:minutes.search:read/vc:record:readonly/docs:document.content:read/search:docs:read,可作 A 所需 scope 参照。
**🔎 妙记可见性(2026-07-23,香蕉大王管理后台截图核实)**:飞书**没有"新妙记默认组织可见"的管理员总开关**——视频会议→会议设置→规则配置详情页只有:录制开关/自动录制、录制文件对外分享/保护/下载审核、智能纪要生成/邀请函,无"妙记默认可见范围"。妙记默认=**仅组织者可见,非组织者需申请**。→ **不走"设默认可见",改走"服务账号当会议组织者"**:建会那步用服务账号身份建(现归面试官,改成服务账号建+面试官当主持人),组织者原生可看妙记→服务账号直接读,免任何可见性设置、免面试官动手。⚠️待建时验证(服务账号当组织者能否读妙记;理论成立=组织者可看+用户身份能读均已验,但组合未亲测,别当定论)。**依赖收敛为**:①玄玄开用户 scope+redirect ②建会改用服务账号身份+服务账号 OAuth 一次。
**✅✅ A 核心已端到端打通(2026-07-23,服务器实测,秒聘 app cli_aad38 自己的用户 OAuth)**:香蕉大王本人 HR 账号授权秒聘 app 一次(浏览器 authen/v1/authorize→localhost:8080/callback 拿 code→服务器 authen/v2/oauth/token 换)。实测:①换 token code=0、**含 refresh_token**(offline_access 已授)、expires_in 7200②`suite/docs-api/search/object` 搜"文字记录 线上面试"=10 篇**真实面试**(Marry/邢质斌/张玉婷/肖慕杨/李郡/章真…)③`docx raw_content` **读出 Marry 那场完整逐字稿 9929 字**(@马瑞/@张玄玄 带时间戳)④token 落盘 `/opt/aihr-table-service/data/user_token.json`(容器 /app/data,含 refresh,自动续)。**用户身份搜+读真实妙记逐字稿=生产可用,不再是假设。** ⚠️OAuth 踩坑:①redirect 用 `api-explorer/loopback` 会被调试台吞掉 code→改用 `http://localhost:8080/callback`(页面打不开但 code 停在地址栏)②读 docx 正文要 `docx:document:readonly`,只给 docs:document.content:read 报 99991679③authorization code 有效期极短(~1分钟),换要快④offline_access 要在权限管理显式加、authorize scope 带上才有 refresh_token。**已开用户 scope**:docx:document:readonly + docs:document.content:read + search:docs:read + offline_access。
**剩余(全我方)**:①部署 feishu_user.py+rule10 上服务器+接 main.py cycle_slow(rule9 前)②确认 feishu_user.refresh() 用落盘 token 能续③DRY 跑验证 rule10 搜得准④真面试 E2E⑤确认香蕉大王账号能否看别的面试官的面试(看不到再上"服务账号当组织者")。
**A 建设(进行中,新文件不碰线上)**:①`feishu_user.py` 用户 token 客户端(OAuth 换/刷 token+搜文字记录+读正文)②自动收集 rule(按 `文字记录:线上面试-{岗位}-{姓名}` 搜→填【逐字稿链接】→触发 rule9;上线必先 seeding)③`SETUP-全自动逐字稿.md`。**两个外部依赖(gates 上线)**:玄玄在 app 开用户身份 scope+redirect URI;定一个服务账号做一次 OAuth+妙记默认组织可见。
**香蕉大王已做**:把一篇妙记设组织可见(=A 第 1 步的一次,但需变默认/统一)。
**⚠️ B(半自动)SOP 也要改**:`面试官-逐字稿SOP.md` 原写"导出+设组织内可读→app 能读"——**错**,组织可读不够,导出文档得**显式分享给秒聘 app** app 才读得到。B 现有兜底价值有限,除非配一个"共享给 app 的文件夹/知识库"让面试官把文字记录丢进去。
**rule9 现状(不受影响)**:读 `/docx//wiki/` 链接出面评的主逻辑 7/19 E2E 通;但前提是那篇文档 app 有权限读(自建或被分享)。`verify_doc_read.py` 为本轮一次性验证脚本。

## 🟡 逐字稿自动收集·调研记录（2026-07-23·部分结论已被上面🟢🟢推翻）

> ⚠️ 本节结论"app 读妙记被平台堵死→只能走用户身份 OAuth"**已被上面🟢🟢🟢的轻路发现推翻**:被墙的只是 `/minutes/` transcript API(归属),而妙记生成的**「文字记录 docx」app 能按标题搜到+读**——绕开了墙,不需要 OAuth。下面调研记录保留作背景。

**目标**:面试后自动把逐字稿收进【逐字稿链接】→ rule9 出面评。**在服务器用 cli_aad38 app 身份实测,结论如下(调研脚本 verify_minutes.py/create_test_meeting.py/create_meeting2.py 已入库,一次性,不进镜像)**:
- ✅ **VC 录制接口租户级**:`list_by_no`(会议号→meeting_id)→`GET /vc/v1/meetings/{id}/recording` 拿到妙记链接。app 能读**任何**会议的录制。已开权限 `vc:record:readonly`。
- ❌ **妙记 transcript 按归属**:`/minutes/v1/minutes/{token}/transcript` app 身份**读不了「人」拥有的妙记,连"组织内可见"也不行**(2091005 permission deny)。已开 `minutes:minutes.transcript:export`(scope 有,归属绕不过)。**这是真正的墙**。
- ⚠️ 机器人建的会议**开不起来**(机器人自己进不去开会;参会人要正确邀请+allow_attendees_start)。
- ⚠️ 通讯录:已开 `contact:user.id:readonly`+获取用户基本信息、管理后台通讯录范围=全员;但邮箱查 openId 仍空(玄玄邮箱 zhangxuaxuan/zhangxuanxuan@juzi.bot 都 code 0 空,待核实真实邮箱/手机)。

**结论**:app 身份全自动读妙记被平台堵死。**下一步走「用户身份读」**:①超管设「会议妙记默认组织内可见」②一个 HR 账号 OAuth 授权(要开**用户身份**的妙记权限,非应用身份)③服务用该用户 token 读 transcript。面试正常由人开录→妙记组织可见→服务用 HR 账号身份读→出面评。**未验证的假设**:用户身份能读组织可见妙记(语义上应能,没实测)。**兜底(现可用)**:HR 把妙记导出成飞书文档、贴进【逐字稿链接】,rule9 已能读文档出面评。

**代码现状**:auto-collection 规则**还没写进 rules.py**(纯调研,主代码未动)→ **并行改其他功能零冲突**。恢复时:新建分支写"用户身份读妙记"逻辑,别直接推 main。

## 🔴 事故复盘·2026-07-23（synced.add bug 刷屏 187 条·已闭环）

**现象**:进度表被无限复制同一条「于兆涵」测试约面记录(AI-HR 里 recvq6afNjJheL,HR评估=约面)→刷出 187 条。**根因**=线上旧代码 rules.py `synced.add(cid)` 引用未定义名(synced 只是 rule1_sync 局部变量)→真实建档必 NameError→`_finish` 的 ok 到不了 True→白名单不落盘→每轮轮询/每次回调都当没处理过、无限重建。**处置(玄玄授权 SSH,本轮玄玄侧亲自部署)**:①`docker stop aihr-table` 止血 ②cleanup_yzh.py 删 187 条(仅备忘录=AI约面同步,0 误伤)+把源头 cid 1784717695223000 加进 data/state.json 白名单 ③rsync 修复版 rules.py(commit 9e561f8:删 synced.add + 豆包判岗位异步化)→`docker build -t aihr-table .`→rm 旧容器→`docker run -d --name aihr-table --network aihr-net -p 127.0.0.1:8090:8090 --env-file .env -v /opt/aihr-table-service/data:/app/data --restart unless-stopped aihr-table` ④验证 45s 不再刷、于兆涵归零。**教训**:①白名单落盘是唯一防重复屏障,`_finish(ok=True)` 必须真跑到 ②SSH 22 被那三个 `until ssh` 死循环疯狂重试触发防爆破封禁,杀掉循环即解封。**⚠️线上现在跑的是 9e561f8(异步判岗位版),已不是旧的 17:48 版**。

## 🟢🟢 交接·2026-07-22（新会话从这里接手）

**服务器现状**：4容器全 Up 且跑最新代码——`aihr-table`(表格,Python)、`miaopin`(触达,NestJS)、`miaopin-console`(中台)、`aihr-nginx`(80入口)。部署方式:表格服务 rsync→/opt/aihr-table-service→docker build/run(`--network aihr-net -p 127.0.0.1:8090:8090 --env-file .env -v data`);触达 npm run build→rsync dist+src→/opt/miaopin-service→build/run(`--network aihr-net --env-file /opt/miaopin-deploy.env -v data`,无-p,nginx时代)。

**⭐约面回调=webhook(实测通,~10秒进表)**:佳芮说的"字段捷径/回调"=飞书多维表格【自动化】,不是事件订阅(我一度搞错,事件订阅延迟40s+还不稳,已弃)。链路:AI-HR表(简历及面评汇总 tblTSVXwu1onvPMa)配了自动化「新增/修改记录满足条件(HR评估=约面)→发HTTP POST到 http://ai-hr.juzibot.com/table-event, body {"record_id":"记录ID变量"}」→ nginx(已加`location = /table-event`→aihr-table:8090)→ 表格服务 api.py `/table-event` 端点 → rules.handle_aihr_event(record_id) 秒建。**webhook即时到达,9秒是豆包判岗位**(后续可把判岗位也异步再提速)。轮询 rule1_sync 留作兜底(慢循环60s)。**防重复**:_sync_one 用抢占锁 _try_claim/_finish(webhook×轮询并发防建两条,踩过:刘云昊建了2条)。

**⭐本轮(7-22)已修**:①面评标题岗位对齐(搬深澜面评时标题用了BOSS名如"后端开发工程师(Golang)",改成标准岗位"后端工程师";进度表面试评价是文本字段不接受富文本段,用纯文本"标题\n链接"飞书自动识别URL可点;_do_sync改+存量11条已批量修)②已读乱回(触达 llm quickIntent 确定性前置:带时间/明确词直判不靠豆包lite瞎猜)③工作时间(触达 inWorkHours 北京9-22点外不聊天)④rule9面评/逐字稿群提醒去除⑤日程30min+去日程面评链接⑥好友通过自动发首条邀约⑦约成去重⑧提速(search+两步写入+快慢双循环)。

**⭐本轮(7-22 续)已做+验证**:
- ✅**约面回调真正提速(最高优先级)**:豆包判岗位(~9s)从建档主路径挪到后台线程(rules._enrich_candidate),记录**秒建<100ms**不再等9秒;岗位/岗位大类/渠道/面评标题/简历解析全滞后 patch,符合玄玄"先出基本信息不挡记录"底线。**本地 mock 单测通过**(scratchpad/test_async_sync.py:建档只含基本信息、耗时0ms、后台回填标准岗位+面评标题岗位对齐)。
- ✅**修真根因(建两条)**:`_do_sync` 里 `synced.add(cid)` 引用未定义名(synced 只是 rule1_sync 局部变量)→真实建档必 NameError→ok 到不了 True→`_finish` 不落白名单→抢占锁形同虚设。这才是"刘云昊建两条"真根因(之前误归因纯 race)。已删,白名单由 `_finish(cid,ok=True)` 落盘。
- ✅**改期同步移动日历日程(#12)**:触达侧 `notifyTimeChange` 里,面试官改一面时间→若已建过日程(scheduleEventId)→`feishu.updateInterviewEventTime` PATCH 日历事件到新时间。tsc 通过(未 E2E,缺真实 Mongo/日历)。
- ✅**#10 主动打招呼**:现有防护已挡住给已约成候选人重复打招呼(`sendWelcome` 排除 INTENT_ACCEPT/WELCOMED/REPLIED,沉默扫描器 sweepIdle 只扫 WELCOMED/INTENT_RESCHEDULE 不扫 INTENT_ACCEPT)。唯一残留主动消息=改期沉默时每日回访一句,是否去掉待玄玄定(见下)。

**⛔外部卡点(不是玄玄能定,要宏佳/开权限)**:
- **#11 备注改姓名+岗位**:秒回服务只有 addFriendByPhone/sendText,**无改备注接口**。要宏佳给秒回"改备注"API 文档才能做。
- **#14 逐字稿自动收集**:卡已知问题#3(飞书不让机器人指定会议主持人→妙记文字稿归属不定),且要首场真实面试验证。妙记搜索方法还没集成进 feishu.py。
- **#15 日程编辑权限**:要飞书管理员给应用开通讯录权限(已知问题#5)。

**❓待玄玄拍板(2026-07-22 已用 AskUserQuestion 问,他离开未答)**:①改建日程逻辑=候选人确认才建(现状/稳妥)vs AI触达就建(原文/但给没确认的人建会议爽约要删)②"定时发好友3小时"=未通过每3h重发/首次加好友3h批次节流/养鱼号拿简历就加(二期)——涉及企微账号风控,不敢猜③改期沉默候选人=不主动发只等超时转人工(对齐"别主动联系")vs 每日回访一句(现状)④转人工要不要做成秒级(需玄玄去飞书进度表【转人工】字段配一条自动化 webhook,像约面那样)。**需求原文飞书文档 `F8C1dAxb0oPHTgxITlFcP1GAnYb`(14:00/11:00/7-21三批,含图)**。

**#13 表格↔中台状态同步**:需玄玄说清具体哪不一致(AI触达/转人工勾选?)再动。**#17 转人工**:现已在5s快循环(非慢循环),不算慢;秒级需②里的自动化 webhook。

**⚠️教训(玄玄批过)**:别吞需求,做完主动报;所有需求过一遍标状态别漏;生产环境改动前本地/测试验证。**分工**:表格服务玄玄侧(Claude)开发+部署,触达/中台宏佳,现玄玄侧也统一改;不走PR直推。

---

## 🟢 最新状态（2026-07-18 已上线并全自动跑通）

**📘 当前功能全景（2026-07-21）**：本地 `项目全书.md`；飞书 https://www.feishu.cn/docx/FWP1dKIWloe9v2xsk6ccRs0wnvg 。玄玄否掉原 11,013 字档案式写法，要求“只基于 GitHub 当前代码，用金字塔讲功能现状”。已拉齐远端：表格 `f7e048f`、触达 `dbc5bbe`、中台 `7dbe224`；新文 1,406 字，塔尖=主链路，三柱=建档/约面/运营，塔底=三个真实边界。表格 Python、触达 NestJS、中台后端均编译通过；中台前端因本机没安装依赖未复验。**本地改稿未提交、未 push**。上一工具未授权推入公开仓库的旧文历史仍待玄玄确认是否删除/改写。

**⭐⭐部署分工定稿(2026-07-19,玄玄)**:**Claude/表格服务方只改代码+commit push;所有部署(三个服务)由宏佳执行**。改完代码→编译测试过→推仓库→群里说一声让宏佳部署。不再rsync服务器、不再docker build/run(紧急故障例外,动手前群里说)。

**✅ 面评格式定稿+深挖排查(2026-07-19凌晨)**：①玄玄批面评排版→**照他示例文档`RDDMdeNbpowX5mxWA2Qcmjp7nZ9`重做**:优点/缺点/分项打分用**飞书原生有序列表**(block_type13,绝不手敲序号-铁律)、字段一行一段、金字塔简洁(rule9输出改JSON+mianping.render_round_eval渲染);②**AI初筛重做=「简历-岗位匹配」**:只评简历可见(硬性门槛逐项核对/匹配亮点/风险缺口/面试需验证),**不打分**(分留给面试),禁评沟通逻辑等面试维度——玄玄批"初筛用面试维度是胡来"的修正;③**深挖出线上最大缺口:LLM无任何key一直裸奔**(意图分类全回退OTHER/知识库问答只有兜底话术,此前E2E的"AI回复"其实全是模板消息)→gatewayChat支持完整chat/completions路径接**火山豆包**顶上(env:ANTHROPIC_API_KEY=ark key+LLM_PROXY_ENDPOINT=ark完整URL+LLM_MODEL=doubao),意图分类7/7、KB问答实测正常(薪资按口径答不转人工+答完拉回约面);Claude/Bedrock key到位换env即可;④修backfill回填时间按轮次写字段(原硬编码一面时间);⑤建日程auto_record实测✓;⑥**待办:cli_aad38缺通讯录权限**(邮箱换openId返回空→面试官当不成主持人→妙记归属有问题,要玄玄/宏佳开contact权限+范围全员);⑦真实对话全流程/微信号加友待真人配合实测。展示用测试行recvpLMF46JCUj+新版面评`KLWldcWnZoR7QIxvttIckG6bnob`保留待玄玄验收。

**✅ 全量回归(2026-07-19深夜,玄玄要求"整测一遍"):全链路通过**：①健康:4容器(aihr-table/miaopin/miaopin-console/aihr-nginx)+nginx透传(/reach /mh/callback /console)✓②/kb权限玄玄已开,知识库全链路通(9973字,触达服务实拉含红线+问答)✓③时间槽位单测✓(修了raw重复拼接)④链路B自动填充✓⑤**规则⑨真实E2E**:贴逐字稿→按知识库固定输出结构生成11字段面评(结论:推76分,分项用人力岗30分制专属体系)→精准插入「一面:」后✓(修了漏import standards)⑥约成链路:backfill INTENT_ACCEPT→**勾【一面】复选框+触达状态=已确认+一面时间+备忘录+群报喜**全对✓。测试数据已全部回滚。宏佳更新已同步(console:RolesGuard即时生效+合并了我们的重发修复;AI-HR无新代码)。

**代码仓库**：https://github.com/p04014664-boop/AI-HR-table-service （**公开**——玄玄拍板，公开前已抹服务器IP；GitHub账号 p04014664-boop，gh CLI 已登录本机）。宏佳触达服务仓库：git@github.com:JhjInsist/AI-HR.git（公开），本地克隆在 `../秒聘服务-宏佳/`（服务器旧版备份在 `../秒聘服务-宏佳-服务器旧版备份/`，含 .env）。**分工铁律（玄玄定的）：所有操作表格=本服务；所有操作Mongo+对外发消息=宏佳触达服务。**

**⭐触达前置自检(2026-07-18晚·玄玄E2E实测后定的规则,已实现部署)**：勾【AI触达】≠立即触达。rule2 先自检 `_REACH_REQUIRED=[联系方式,岗位,一面时间,一面面试官]`，缺任何一项→**不触达**，秒聘bot去句子秒聘群 `<at>` 点勾选的人(last_modified_by,兜底@一面面试官)报"缺什么"，补齐后下轮自动触达。同记录同缺项组合只提醒一次(state.reminded,缺项变化重新提醒)。**背景**：玄玄本人E2E时没填一面时间就触达了,AI欢迎语发"(时间待定)"很尴尬。E2E还发现:接口提速(全表扫→单条直查+search,15s→亚秒,写表异步)、HR岗位匹配不上"人力资源管理专员"配置(加了_ALIAS)、按人力标准包玄玄简历56分vs通用虚高90分。**测试数据已回滚**(删测试行+测试面评doc)。宏佳侧遗留:mh回调有一类"未识别类型"(加好友结果没落库,他侧小缺口);玄玄测试触达的Mongo task在他库里(不碍事,重测会建新task)。

**⭐⭐知识库飞书化+面后AI面评(2026-07-19深夜,已上线)**：①**FAQ知识库表**=进度表base新数据表`tblogUqdG4hxuZ9f`「候选人FAQ知识库」(问题/答案/类型[问答/红线/口径/语气]/启用),已导入176条(Excel157问答+边界说明红线9口径9语气1);**⚠️等玄玄:高级权限里把这张表加进「秒聘」角色**,没加前/kb报RolePermNotAllow。②`GET /kb`(api.py,120s缓存)拼知识库文本;触达llm.answer优先拉/kb(60s缓存)→HR改表2分钟生效,配置台Excel上传退役。玄玄说FAQ"几百道题"的完整版位置待他发(他发的链接其实是面评Prompt文档)。③**规则⑨面后面评**:【逐字稿链接】新值→读docx→prompt=知识库面评文档的壳(standards.prompt_shell,一~十节:固定输出结构/分数规则,实时读)+岗位标准包+逐字稿→豆包→写进面评文档「一面：」后(mianping.insert_round_eval;面试评价非链接时现建文档)→群@面试官补人工结论;妙记页面链接读不了会@提醒贴"文字记录"文档链接。④**⭐存量铁律(玄玄定,记忆已存)**:规则⑨上线没seeding,把148条历史逐字稿当新增刷屏@周子杰,玄玄紧急停服→已修:首启把存量全部预置已处理(evaled_seeded),**以后任何新规则都必须先seeding**。⑤妙记自动搜索:应用身份suite/docs-api/search接口通(code 0),能否搜到面试官私有文字稿等首场真实面试验证;成则全自动填链接。⑥**服务器新格局**:宏佳方案A已上线=aihr-nginx占80(/console→中台,/*→miaopin),**miaopin容器不再发布80端口**(run命令去-p);中台miaopin-console容器:8091。⑦**IP白名单**:cli_aad38被配了IP白名单(99991401),本机直连API全被拒,一次性脚本改在服务器 docker run --rm 跑;群里已问宏佳。

**⭐⭐对话流程v2+约成全链路(2026-07-19晚,玄玄口述第二轮,已上线)**：①**约成动作链**:候选人确认→触达侧建日程(标题`线上面试-{岗位}-{姓名}`、描述带面评链接(rule2/_invite传evalDoc)、**面试官任主持人owner+assign_hosts、auto_record=true**→妙记文字稿归面试官)→backfill(带round)→表格侧**勾【一面】复选框**(=双方达成一致,round对应勾一/二/三面)+群@一面面试官"✅约成"②**改期**:引导给**时间区间**(话术"周四周五下午这样给个范围"),候选人给到具体哪天/钟点(不逼到分钟)→即找面试官拍板(群@,改一面时间=拍板);"下周吧"这种没到天→追问,3轮→转人工③**拒绝两步**:先挽留问原因(rejectAsked),再拒才转人工④**HUMAN意图**(要求人工→转)⑤听不懂**3轮**(原2改3)⑥**薪资不再转人工**(KB改为"面议,面试细聊";answer prompt=知识库优先+常识得体回答+真敏感才转,哨兵词"问下同事")⑦**沉默扫描器**(main.ts setInterval 30min):邀约(WELCOMED)超24h没回→转人工;改期拖延(INTENT_RESCHEDULE无pendingTime)超24h→每日回访,3天→转人工⑧转人工统一动作:表格勾框+状态转人工中+群@面试官"去秒回工作台接手"。**中台协同(宏佳 miaopin-console)**:⚠️ConfigService=**Mongo app_configs优先、env兜底**,app_configs现为空(env生效),中台初始化配置必须写 DRY_RUN=false/TABLE_SERVICE_URL,否则静默覆盖env;nginx方案A会占80、触达容器去-p 80:80(其余run参数不能动);console仓库暂 not found 等他推;cli_aad38发版要和他错开。

**⭐⭐触达对话流程重造(2026-07-19,玄玄口述规格,已上线)**：GitHub协作者已生效(接受邀请后可直推JhjInsist/AI-HR master)。核心规格=**AI目标是拿到确认的面试时间;改期时拿到具体时间必须找面试官拍板,AI绝不擅自定时间**。已实现:①**时间不一致=改期提案**:候选人给的时间≠约定(sameAsScheduled按天+半天/钟点比对)→不建日程,回"我和面试官确认下"→pendingTime存任务→backfill带expectTime→表格置"要改期"+群@一面面试官"改一面时间=拍板"→面试官改时间→规则⑧/notify直推候选人→候选人确认→此时才建日程;②**改期追问**:说改期但时间不全→extractTimeSlot槽位(date/part/clock,"周五下午"级)缺啥问啥,**3轮拿不到→转人工**(rescheduleAsks);③**连续2轮OTHER听不懂→转人工**(otherStreak);④DRY_RUN已改false(之前backfill被dry挡着,触达状态列一直没动过——真相:触达侧回填从没生效过)。**人工介入边界(已实现)**:要求人工/薪资类/知识库答不上/拒绝/加友发送失败/改期3轮/听不懂2轮。**待拍板(没实现)**:沉默跟进(24h催1次48h转人工?)、拒绝时要不要挽留一句、QUESTION答完拉回主线、条件式改期("等我看看")的定时回访。

**⭐⭐两服务统一接管(2026-07-19,玄玄拍板"你统一去改")**：不再区分我方/宏佳服务器——**触达服务(miaopin)的代码和部署现在也归我们改**。已统一落地:①**微信号加友**:createTask 支持 wxid 入参(跳过手机号校验,微信号当搜索词发秒回 addFriend——企微本就支持手机号/微信号搜索);②**话术分轮次**:欢迎语模板 {round} 占位,任务带 round,二面邀约不再说"一面约在";③**POST /notify 改期直推**:表格侧规则⑧优先调它,候选人已绑会话→秒推新时间+回到待确认态,没会话→退回重触达;④**部署真相**:同事之前的容器里根本没配 TABLE_SERVICE_URL(他说配了但没进容器,backfill一直没真打到表格服务),已补 `http://aihr-table:8090` 并验证互通;线上也没带bdd2de7,本次部署才真正带上。**miaopin部署流程(以后照此)**:本地`npm run build`→rsync dist+src+package*→`/opt/miaopin-service`→docker build→run(--network aihr-net -p 80:80 --env-file /opt/miaopin-deploy.env -v data)。env-file=/opt/miaopin-deploy.env(从旧容器抄的+TABLE_SERVICE_URL;DRY_RUN=true但实测不拦加友/发消息,没动)。**代码推送**:JhjInsist/AI-HR 无写权限,统一推 fork `p04014664-boop/AI-HR` master(线上以我们部署为准,仓库同步靠fork,玄玄可让宏佳给权限或转移仓库)。

**⭐场景对齐第一轮(2026-07-19,玄玄口述)**：①转人工语义定稿=勾:人工模式/取消:切回AI(线上即此)②**规则⑥转人工超时提醒已删**(转人工后去秒回工作台看消息即可)③**轮询30s→5s**(.env POLL_INTERVAL_SEC=5;8规则共享1次拉表,频率OK已观察零限流)④**规则⑦轮次推进已实现但停用**(main.py注释,等按场景聊完再开)⑤**联系方式栏语义定稿=「能联系上他的微信号」**:默认手机号=微信号;加不上好友→HR电话人工校正→回填(可能是微信号)→**联系方式变化且勾着=自动重触达**、**取消勾选再勾=重触达**(reached从list改{rid:联系方式}老格式自动迁移);非手机号格式→payload带wxid字段。**⚠️等中台(宏佳):微信号加友**——他createTask校验`/^1[3-9]\d{9}$/`会把微信号拒掉+秒回加友接口要支持按微信号搜索,这个没对齐前微信号触达发过去会被拒(我侧日志能看到)。

**⭐主干道P0+轮次推进已上线(2026-07-19,玄玄拍板"直接提主流程")**：分工定稿=玄玄走主干道流程细节、宏佳做中台;不再走PR(PR#1/#2都已关,宏佳bdd2de7自行同步了二次触达修复=消息匹配加手机号兜底)。新上线:①**「触达状态」单选字段**(玄玄没建我用句子局长CLI建的,9选项:待触达/已发好友申请/已加上好友/已发邀约/已确认/要改期/已拒绝/转人工中/触达失败),backfill/handover/rule2/rule5全链路写入;②**规则⑥转人工超时**:勾转人工>24h没取消→群@提醒一次;③**规则⑦轮次推进**:一面反馈=通过→二面时间+面试官没齐→群@提醒排面(每轮一次);齐了→自动`_invite`调/reach发二面邀约(老好友重触达,靠宏佳bdd2de7兜底绑定),三面同理;**授权模型=首轮勾AI触达授权全程,后续轮自动**;④**规则⑧改期联动**:已触达候选人当前轮时间被改→自动重发邀约+群通报,面试官改表格=确认改期;⑤**性能**:每轮只拉一次进度表8规则共用(原来每规则各扫一遍);⑥interviewTime改传毫秒字符串(裸number会让宏佳侧.trim()崩)。**中台待宏佳**:round参数的话术分轮(现在二面邀约话术还是"一面约在";/reach已带round字段)、主动推送消息接口(改期即时通知)。

**⭐全局方案已出(2026-07-18深夜,玄玄休息前布置)**：全盘体检+下一步方案文档 → 本目录`全局方案-下一步.md` + 飞书 https://juzihudong.feishu.cn/docx/Hh40doGqOo7MpyxhGT1cVawznff 。**等玄玄拍板3件事:①催宏佳合PR#2 ②建「触达状态」单选字段 ③二面三面是否首轮授权后自动**。深夜体检:反向转人工全链路验证通(接口→Mongo双向)、修掉rule5把NestJS 201当失败无限重试的bug(周子杰那条重试84次)、白名单完整(synced74)、日志清零。**玄玄的AI约面测试行已被同事清掉,表里只剩他的在职员工记录(绝不能碰)**;他的Mongo触达任务仍未绑wxid(二次触达bug未修,宏佳线上代码=旧onFriendConfirm,已验证编译产物,他说"做的是一件事"不成立,PR#2保留)。

**联调状态(2026-07-18晚)**：宏佳已完成触达服务去表格化并部署;我方已群发三件事就绪+base URL `http://aihr-table:8090`(他配 TABLE_SERVICE_URL 即联调);反向转人工(HR勾框→停AI)已提 **PR https://github.com/JhjInsist/AI-HR/pull/1**(fork p04014664-boop/AI-HR,分支handover-endpoint),等他合+部署。**待对齐分歧:/reach 触发=勾AI触达(玄玄定)vs 一面信息就绪(宏佳文档),已在群里提出。**

**⭐服务间接口（2026-07-18晚,已上线互通）**：按宏佳定的 `秒聘服务-宏佳/docs/触达服务接口文档.md` 实现了表格服务侧 HTTP 接口(api.py, 端口8090)：`POST /progress/backfill`(回填备忘录/一面时间,dataId定位、phone兜底) + `POST /progress/handover`(AI判定转人工→置【转人工】=是+备忘录记原因) + `/health`。容器加入宏佳建的 docker 网络 **`aihr-net`**，他的服务调 **`http://aihr-table:8090`**(容器内实测通)；宿主机调 127.0.0.1:8090。规则② `/reach` 入参已对齐契约{dataId,phone,name,position,interviewer,interviewTime}(触发仍按玄玄定的勾【AI触达】,非宏佳文档写的"一面信息就绪")。**转人工双向**：HR勾框→rule5→宏佳/handover→Mongo停AI；AI自判→宏佳调我/progress/handover→我置框=是(rule5回声同步Mongo,幂等收敛不成环)。进度表【转人工】复选框玄玄已建,rule5已在盯。

**规则⑤转人工（2026-07-18新增，两端已写完）**：进度表【转人工】复选框(玄玄要建,还没建,建了自动生效)变化 → 本服务 POST 触达服务 `/handover {dataId,handover}` → 宏佳服务更新 Mongo reach_tasks.humanTakeover → 候选人消息 AI 静默不接待；取消勾选恢复AI。本服务侧已部署；**宏佳侧代码已提交进他仓库本地克隆(commit 490ada9: schema+/handover接口+onMessage拦截,tsc过)，但他服务器容器还是旧代码，endpoint 上线要他部署**——rule5 对 404/失败会warning+下轮重试，无害。

**项目文档（已发句子秒聘群）**：https://juzihudong.feishu.cn/docx/EDRyduP9uo8SoGxPLkVcZdGynEg 。句子秒聘群 chat_id=`oc_8f33f2eb5afd3efb810ed338d995cf3f`，**发群用秒聘bot(cli_aad38)API直发**，句子局长bot不在此群(230001)。

**部署**：Docker 容器 `aihr-table` 跑在服务器 `公司服务器(IP不入公开仓库,见服务器/内部台账) /opt/aihr-table-service`（与宏佳触达服务 `miaopin` 并存），句子秒聘应用身份(cli_aad38)、每30秒轮询、DRY_RUN=false 真写、不依赖任何人CC/登录。`.env`（密钥）在服务器上，改代码用 `rsync` 到该目录再 `docker build && docker run`。

**应用**：句子秒聘 `cli_aad38fd84da1dbb3`（app_secret 与豆包 ARK key **不进仓库**——在服务器 `/opt/aihr-table-service/.env`，或飞书开放平台/火山方舟控制台查）。已开权限：base:record读写删、drive上传、**docx:document(应用身份)**。真进度表高级权限里给「秒聘」角色配了"可编辑"。豆包 model `doubao-seed-2-0-lite-260428`(文字+视觉)。

**三条链路都实测通**：
- 链路A(约面自动同步)：点约面→30秒自动进真进度表(岗位判断/身份/手机/面试官last_modified_by/简历附件全齐)。**白名单 data/state.json 预置70个老约面→绝不碰**。
- 链路B(手动传简历)：进度表空白行丢简历→自动读(PDF直读/图片豆包看图)→填姓名/手机/身份/岗位(从简历经历推测→映射标准岗位)。只碰"空白行+有简历+备忘录空"。
- **面评生成**：链路B候选人自动生成面评文档挂进面试评价。结构对齐深澜：**一、简历(嵌原始简历文件) / 二、AI初筛(按岗位标准包评分) / 三、面试评价**。

**⭐核心原则(玄玄反复强调)**：一切原点=HR知识库的岗位标准包。**面评评分实时从「AI面评Prompt文档」`Nsgbw1j1Bi1IYUkG6kkcaKcDnFe` 读**(按【岗位配置N】分段，standards.py，120s TTL，知识库改了自动跟上，不写死)。深澜同款尺子。

**代码**：config/feishu/doubao/resume/standards/mianping/rules/main.py + Dockerfile。一次性脚本 run_one.py(单人)/gen_mianping.py(补面评)/rejudge.py(补岗位)不进镜像。

**关键坑/教训**：①真进度表高级权限→附件下载要用附件对象的 `url` 字段(非medias/download)②docx嵌文件=建block_type23返回视图块33、真文件块是其子块、上传parent_type=docx_file到子块再patch replace_file③open_id分应用(读写同一应用才能设人员字段)④进度表混着在职员工，去重别只靠姓名⑤权限分"用户身份"vs"应用身份"，服务要应用身份那栏。

**⭐岗位判断(2026-07-18修)**：手动简历的岗位**先从BOSS文件名`【岗位_城市 薪资】姓名.pdf`抓**(resume.position_from_filename)——这是候选人真实投递岗位、最权威；抓不到才退回读正文猜。之前只读正文猜，姜欣妍有PM实习被误判"产品团队"，实际文件名写着`【AI管培生（市场）】`。管培生等分方向的岗位：standards.rubric_for(fs,岗位,hint=文件名岗位) 用hint里的方向词(市场/技术/出海/政务)在多个同名配置里选对标准包。岗位会写进面评标题`面试评价-{岗位}-{姓名}`。

**⭐文档权限(2026-07-18修)**：应用建的docx默认只有应用是owner、HR打不开改不了。mianping每建一份自动 `fs.set_doc_org_editable`→设「组织内可编辑」(link_share_entity=tenant_editable)，公司同事拿链接即可编辑。已回补给之前3份。

**⭐校正联动(2026-07-18新增,rule4)**：HR在进度表人工改【岗位】→ 服务自动发现"岗位字段≠面评标题里的岗位"→ 改面评标题+按新岗位标准包重打AI初筛分。**只碰备忘录=手动简历·AI解析 的行(深澜的面评绝不动)**，「一、简历」「三、面试评价(HR手写)」整段不碰(mianping.resync 用 replace_section 只换二节)。幂等：标题一致=零成本跳过。已在测试文档E2E验证(产品经理→后端工程师,HR手写保留)。standards.rubric_for 改为**岗位字段优先**定配置、文件名hint只兜底/消歧方向。

**待办/可选**：范子腾重复行已清(渠道BOSS-惠合并进保留行recv5qGtD4bscr后删了1334)；第3份手动简历(后端·猎头推荐PDF无【】)没抽到姓名；面评生成慢(每份30-40s)。**真表删记录被Claude安全拦截需用户确认**——设计上删除都先问玄玄。

---

## 当前状态（2026-07-18）
- **v1 建成**：10 文件的独立 Python 服务，能 Docker 部署。
- **已用句子秒聘应用身份(cli_aad38)跑通 DRY_RUN**：读真 AI-HR → 判岗位 → 下载+解析简历(补身份/手机) → 设面试官(last_modified_by) → 规则①拼记录。规则②读进度表判 AI触达。全程无 CLI、无个人登录。
- 实测(限3人):刘珂/赵景渊/尹翼森 岗位=测试工程师/研发团队、身份/手机从简历读出、面试官带上,均正确。

## 还等的（阻塞真跑）
1. **句子秒聘开权限**：`base:record:delete` + `drive:drive`(上传附件)。已有 retrieve/create/update。
2. **真进度表(JUCZ/tblBed)授权给句子秒聘**：现在 `RolePermNotAllow`。授权后把 `.env` 的 `PROG_*` 指向真表。
3. 授权后：先 `DRY_RUN=true --once` 演练确认字段映射，再 `DRY_RUN=false` 真跑。

## 关键 ID
- AI-HR 来源表：`H4NTbtLkia9z3fsO0c7cWDWNnod / tblTSVXwu1onvPMa`（12字段，含联系方式，1482条、约面69）
- 真进度表：`JUCZbMNaSaoviosYIsjcRKcynKc / tblBedUZDTl2PASn`（混着候选人+在职员工，去重必须用候选人ID别用姓名）
- 测试进度表(现默认)：`WzXpbCdYgaZDk0s7dSiczy20nnc / tblVRrAmRPtQsY1L`
- 触达服务：`http://ai-hr.juzibot.com`（宏佳，公司服务器容器 miaopin）
- 豆包模型：`doubao-seed-2-0-lite-260428`（同一模型文字+视觉）

## 待办 / 下一步
- [ ] 权限到位 → 切真表演练 → 真跑
- [ ] 部署上服务器(Docker，照宏佳触达服务方式)，data/ 挂卷
- [ ] **手动传简历那条链路**(链路B)：进度表【简历】栏收到附件→解析→回填字段，尚未写(引擎 resume.py 已就绪，缺触发+回填)
- [ ] 去重升级为「表即状态」(现用 data/state.json 本地文件)
- [ ] AI触达字段：真进度表叫「AI触答」(笔误)，代码已兼容两种名；玄玄可能改名

## 坑/教训
- 飞书 open_id **分应用**：读写必须同一应用，否则人员字段(面试官)写不进。
- 真进度表混着在职员工(张玄玄本人是员工记录)，去重只靠姓名会覆盖真人 → 用候选人ID。
- 附件跨表要「下载→上传」，upload 需 drive 权限。
- 无删除权限时 batch_delete 静默失败，要查返回码。
