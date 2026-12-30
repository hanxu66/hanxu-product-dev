# 独立验收与回传

## 先确认工作环境

开发方先查项目及主版本的验收记录。验收方须是没参与本候选开发或修复的独立对话。仅切换口吻、角色或在开发对话里重新打分不能充当独立验收。只测或受邀复验的验收方不修改项目、不发起下一轮。只准备交接时只写材料。

只有宿主允许打开、复用、发送和等待独立对话，双方能访问同一个可信项目目录，有真实对话标识和适用的本地工具，且有相应授权时，才自动交接。只在运行中的对话内推进。脚本只记录和核对本地文件，不能建立或认证对话。不要设置或伪造身份变量，遇到身份冲突或未知记录就停下核对。交接目录仅保存在本地，不随代码公开。

## 无法自动交接时

给出下列交接单，用本轮已知内容填写。若有独立测试环境，交给未参与开发的验收者按下节执行，并保存报告。若独立性、权限或版本无法核实，就交付自测结果并标明“独立验收待完成”。不以缺少工具为由安装插件或改全局设置。

> 请独立验收项目〔项目〕的〔主版本、构建、入口及文件校验值〕。本轮只测不改。按〔用户确认记录与判据〕走完〔任务编号与输入〕，检查〔成品、反例与禁止动作〕。环境与费用上限为〔限制〕。报告保存在〔本轮新目录〕。逐项记录实见和证据，注明未测与阻塞。向〔原开发对话或项目记录〕回传项目、构建、轮次、结论和报告位置。

## 验收方如何判断

1. 找到用户确认的要求、曾出问题的输入、限制和真正运行的版本。从正常使用入口复现，核实成品而非照抄自测。缺标准、只有模拟页、运行版本不同均不能判完整通过。
2. 按[测试方法](build.md)逐项执行。保留首次失败、修改后再用、撤销、冲突、变体和全新任务。按用户能否独立拿走可用成果判断，记录人必须介入的位置。涉及 AI 的核验要看实际模型结果。证据去敏。
3. 报告写轮次、版本、输入、预期、实际、证据、统计、阻塞、缺陷及复现步骤。部分覆盖标局部结论。验收结束后不修代码，不操作发布。

## 自动模式操作手册

以下供助手执行。需要 macOS 或 Linux、Python 3.10+ 标准库、本地普通文件系统和宿主提供的 CODEX_THREAD_ID。变量全部取当前项目实际值。S 是本 Skill 目录，H 为 S/scripts/handoff.py，R 为项目固定交接目录，W 为本次输入材料的新目录，F 为 prepare 输出的 folder。每个构建用唯一 BUILD。不要在安装目录创建项目数据。以下命令在同一项目根目录按需运行，出现非零退出先看错误，禁止跳过。

### 开发方

把已确认的原件及版本、启动办法、全部必测编号和预期、场景、预算、原开发对话与回传位置写到 W/brief.json。最低结构示例如下，实际补齐所有任务。W/selftest.md 留真实同版通过证据。BASIS 是确认依据文件，APP 是实际候选文件，涉及多文件的两个参数均可追加路径。清单覆盖所有决定运行行为的交付文件，记录目录放在候选之外。

```json
{"build":"1.0.1","scope":"full","required":["A","B"],"checks":{"A":"重开后数量保持","B":"拒绝错误输入且旧数据不变"}}
```

```sh
python3 -B "$S/scripts/snapshot.py" create "$W/manifest.json" --standard "$STANDARD" --candidate "$BUILD" --basis "$BASIS" --build "$APP"
python3 -B "$H" prepare "$R" --project "$PROJECT" --major "$MAJOR" --manifest "$W/manifest.json" --brief "$W/brief.json" --selftest "$W/selftest.md" --stage development --selftest-passed
```

- 只有已授权的正式实现且自测实际通过才执行。修复上一轮失败或受阻时改用 `--stage repair --previous 上轮key`。首次接入已有同项目同主版本对话时加 `--existing-reviewer 已核准的对话ID`。仅明确指定另开时用 `--new-thread-request 对应指令编号`。不要从日期猜主版本。
- 先查返回的 next。reuse_thread 用 reuse 指定的原独立对话，create_thread 才可按权限新建，resume 仅查询旧进度。首次新建时告知轮次、F、原开发对话和只测要求，等待绑定。已存在时先绑定再通过宿主交给该对话。务必核实接收方 ID 和发送回执。遇到中断先查原轮次、原对话和原消息，勿重复派发。原对话不可达时保留未完成记录。
- 用真实 REVIEWER 执行下列命令。开发方在宿主内等待并查询进度；收到通知后必须读取本轮实物。不能等待时给出下一次恢复点，不能宣称后台监听。

```sh
python3 -B "$H" bind "$F" --reviewer "$REVIEWER"
python3 -B "$H" status "$F"
```

### 验收方

从自身对话运行 status，核对 next 为 review。按上文真实测试，交卷前再核对候选。报告正文必须包含本轮 key 和构建号。所有本轮报告和附件都放在 F 下。失败、受阻或仅专项验收分别选 failed、blocked、focused，使用下列命令，把 OUTCOME 设置成相应值。失败依旧要回传。

```sh
python3 -B "$H" finish "$F" --outcome "$OUTCOME" --report "$F/report.md"
```

只有独立验收者实测所有约定项、确认完整通过且没有阻塞，才把逐项原始记录写入 F/cases.json，证据放 F/proof/。下面为字段示意，key 必须取本轮值，证据必须能实际证明结论。

```json
{"key":"本轮标识","build":"1.0.1","open_blockers":[],"ready":true,"cases":[{"id":"A","actual":"重开后仍为三件","status":"passed","evidence":"proof/reopen.txt"},{"id":"B","actual":"拒绝负数，仍为三件","status":"passed","evidence":"proof/negative.txt"}]}
```

```sh
python3 -B "$S/scripts/check_review.py" "$F"
python3 -B "$H" finish "$F" --outcome passed --report "$F/report.md" --machine "$F/machine.json" --gate "$F/gate.json"
```

### 开发方核收

重新读取 status 和原始报告，逐项核验构建、轮次、发送方、必测范围、证据与文件摘要。若候选已变，仅作历史回执，不放行当前版本。确认收到的结论后执行以下命令，检查 next 为 received。收件只证明读过结果。失败按原权限修复、在新构建上自测再复验；受阻先恢复缺少的条件。独立验收不能代替发布授权。

```sh
python3 -B "$H" ack "$F" --reviewer "$REVIEWER" --build "$BUILD"
python3 -B "$H" status "$F"
```
