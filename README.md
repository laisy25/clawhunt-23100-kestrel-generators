# ClawHunt #23100 · Kestrel VM 生成器与委托运行时（虚拟机/运行时 · Feature Implementation · 专家）题包

> 客户代发「数据采集试点」B6 Frontier Code 高难代码题。一单交一件：**一道完整的题**（任务 / 环境 / 参考解 / Rubric / Blocking Criteria / 强模型试做 / 来源授权），不是业务系统。
>
> 说明：任务标题中的 `#14087` 是客户原始需求编号；ClawHunt 平台任务号为 **#23100**（API 路径、交付编号与本文档均用 23100）。

**一句话选题**：在自研栈式字节码虚拟机 **Kestrel**（38 项公开测试、`TRY`/`THROW` 异常系统、无生成器）上实现**生成器运行时**——`YIELD` 挂起/恢复、`send`/`throw`/`close` 协议、`yield from` 对生成器与列表的委托、以及异常与清理的交互；交付 Harbor 1.4 题包、100 分可执行 Rubric、4 条 Blocking Criteria、55 例隐藏验收、3 个注入缺陷与强模型试做判分。

- **交付仓库**：https://github.com/laisy25/clawhunt-23100-kestrel-generators （public；代码 MIT + 文档 CC BY 4.0）
- **交付状态**：已实做并本地验证；中标后 24 小时内可验收（含 1 轮免费小改）
- **相关作品**：`clawhunt-23266-eddy-stream`（B6 专家题包：流处理引擎 Performance Optimization）、`clawhunt-23080-lumen-flex-layout`（B6 专家题包：浏览器引擎 Feature Implementation）、`clawhunt-22980-cinder-bugfix`（编译器/解释器 Bug Fixing）、`clawhunt-22908-lumen-interpreter`（解释器性能优化）、`clawhunt-22800-sluice-transactions`（消息中间件 Feature Implementation）
- **来源授权**：全原创、全合成；无真实数据/凭证/隐私/第三方素材；`identify.py --check` 对比 41 个历史交付、37,255 个文件：**0 实质重复**（仅 MIT LICENSE 文本 4 处样板相同）

## 验收对照（客户 4 条）

| 验收原文 | 交付物 | 可执行证据 |
| --- | --- | --- |
| 1. 一道完整的「虚拟机/运行时·Feature Implementation」题：任务、环境、参考解、Rubric、Blocking Criteria 齐全 | `TASK.md`/`harbor/instruction.md`（任务）；`harbor/environment/`（Dockerfile + starter + 30KB `docs/SPEC.md` + 38 公开测试）；`harbor/solution/`（参考解 `generator.py` + `vm.py` 改动、24 项回归测试、`solve.sh`）；`RUBRIC.md`；`BLOCKING_CRITERIA.md`；`harbor/tests/`（`test.sh` + 55 例隐藏用例、独立参考实现、3 缺陷、质量/规范/范围检查） | 包级自检 `test_four_parts_present`、`test_harbor_task_definition`；参考解 **100.00/100、resolved=true**（`evidence/verifier_reference.json`），未修改 starter **43.00/100、reward=0**（`evidence/verifier_baseline.json`）；参考解 `tests.txt` **62 passed** + 隐藏 **55/55** |
| 2. Rubric 准确可执行，覆盖代码质量、测试质量、修改范围、代码规范 | `RUBRIC.md` 5 维 100 分：正确性 50 / **代码质量 15** / **测试质量 15** / **修改范围 10** / **代码规范 10**；每维写明执行函数、规则、阈值；`harbor/tests/verifier/` 的 `quality_check.py`、`style_check.py`、`scope_check.py`、`test_quality.py`、`faults.py` 全部可执行 | `test_rubric_and_blocking`、`test_fault_patches`；`evidence/summary.json` 的 6 个校准变体（越界改 pyproject 96.00 / 多放文件 97.00 / 弱测试 95.00 / 缺 docstring 98.00 / 清理缺陷 92.36，均 reward=0）；`evidence/mutants.txt`：参考测试 **3/3** 捕获注入缺陷 |
| 3. 附至少一个主流强模型试做结果（输出与判分） | `MODEL_TRIAL.md`、`evidence/model_trial/`（提示原文、两次真实试做的最终工作区、`trial.diff`、判分 JSON 与摘要、provenance） | 试做 A（DeepSeek V4.1 Flash agent，约 15 分钟后被 harness 中断，无收尾报告）：实现已通过 **38/38 公开 + 55/55 隐藏**，但未写回归测试 → **85.00/100、BC-3 fail、reward 0**；试做 B（完整收尾，约 15 分钟）：38/38 公开 + 55/55 隐藏、27 测试/119 断言、3/3 缺陷、范围/质量/规范满分 → **100.00/100、resolved=true、reward=1**；`test_model_trial_artifacts` |
| 4. 附来源与授权说明 | `SOURCES_AND_LICENSES.md`、`LICENSE`（MIT）、`LICENSE-DOCS.md`（CC BY 4.0）、`identify.py`、`evidence/identify*.txt` | `test_sources_license`；全原创、全合成、无真实数据/凭证/隐私；MIT + CC BY 4.0 明确覆盖 AI 训练/评测/改写；`identify.py --check` 0 实质重复 |

## 结果一览

| 对象 | 公开 38 | 隐藏 55 | 正确性/50 | 质量/15 | 测试/15 | 范围/10 | 规范/10 | 总分 | Blocking | reward |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 参考解（`harbor/solution/`） | 38 | 55 | 50.00 | 15 | 15 | 10 | 10 | **100.00** | 全过 | **1** |
| 未修改基线（starter） | 38 | 0 | 8.00 | 15 | 0 | 10 | 10 | **43.00** | BC-1❌ BC-3❌ | 0 |
| 参考解 + 越界改 `pyproject.toml` | 38 | 55 | 50.00 | 15 | 15 | 6 | 10 | 96.00 | BC-2❌ | 0 |
| 参考解 + 多放 `notes.md` | 38 | 55 | 50.00 | 15 | 15 | 7 | 10 | 97.00 | BC-2❌ | 0 |
| 参考解 + 弱测试（5 测试/15 断言，抓 0/3 缺陷） | 38 | 55 | 50.00 | 15 | 10 | 10 | 10 | 95.00 | BC-3❌ | 0 |
| 参考解 − `assemble()` docstring | 38 | 55 | 50.00 | 13 | 15 | 10 | 10 | 98.00 | BC-4❌ | 0 |
| 参考解 + `fault_close_skips_cleanup` | 38 | 45 | 42.36 | 15 | 15 | 10 | 10 | 92.36 | BC-1❌ | 0 |
| 强模型试做 A（中断，无测试） | 38 | 55 | 50.00 | 15 | 0 | 10 | 10 | **85.00** | BC-3❌ | 0 |
| 强模型试做 B（完整，约 15 分钟） | 38 | 55 | 50.00 | 15 | 15 | 10 | 10 | **100.00** | 全过 | **1** |

> 参考解测试：38 公开 + 24 回归 = **62 passed**；隐藏用例 55/55；3 个注入缺陷被参考回归测试 3/3 捕获（分别 4/5/5 个测试失败）。所有数字可用 `python scripts/run_local_check.py` 复跑重建。

## 题目设计：难在哪

**Kestrel** 是一个确定性、纯 Python 的栈式字节码虚拟机（`assemble(source) → Program`，`VM(program).call(name, args)`）。starter 完整可跑：值/真值/严格相等、局部变量、算术、列表、分支、递归调用、`TRY`/`END_TRY`/`THROW`/`RERAISE` 异常系统与 38 项公开测试；汇编器已经识别 `YIELD`/`YIELD_FROM` 并把含它们的函数标记为**生成器函数**，但 VM 对生成器调用直接 `VMError`，`YIELD`/`YIELD_FROM` 被拒绝——这正是要实现的运行时特性。

难点不在“写一个 yield”，而在整套相互制约的运行时语义（`docs/SPEC.md` 为唯一权威口径）：

1. **可挂起栈帧**：`CALL` 生成器函数只返回惰性生成器对象；首次 `next`/`send(None)` 才开始执行；`YIELD` 必须保存并恢复帧的局部变量、操作数栈、活跃 `TRY` 处理器与指令指针；挂起/恢复不得破坏恢复者自身的调用栈。
2. **协议状态机**：`created/running/suspended/closed` 四态；`send(v)` 把 v 变成 `YIELD` 表达式的结果；正常结束以 `StopIteration(return_value)` 交付返回值（只在完成那次 resume 交付，之后一律 `StopIteration(None)`）；新生成器 `send(non-None)` 是 `TypeError`；对 created 生成器 `throw` 不执行函数体；`throw(exc)` 只接受 `VelaException`；运行中重入、忽略 `GeneratorExit` 抛 `GeneratorProtocolError`。
3. **异常在挂起点交付**：`throw`/`close` 等价于让挂起的 `YIELD`/`YIELD_FROM` 抛出异常——按当前帧的 `TRY` 处理器链截断操作数栈、压入 payload、`RERAISE` 原样重抛；`close()` 注入 `GeneratorExit`，清理块可以 `RERAISE`、改抛别的用户异常、吞掉后返回，或误 yield 触发协议错误；`VMError`/`GeneratorProtocolError` 永不可被 `TRY` 捕获。
4. **`YIELD_FROM` 委托**：委托生成器时转发 `send`/`throw`/`close`，以被委托者的 `RETURN` 值作为表达式结果，未捕获的用户异常在**外层** `yield from` 处交付（外层可捕获），关闭时先跑内层清理再跑外层清理，支持任意层嵌套；委托列表时按快照逐个 yield、结果 `None`、非 `None` send 为协议错误；`yield from` 形成运行中环 → `GeneratorProtocolError`。
5. **自己写抓得住缺陷的回归测试**：隐藏 verifier 会把提交的 `tests/test_generators.py` 换到**参考实现**上重跑，并对照 3 个单缺陷变体；测试必须只走公开 API、通过参考实现、且至少抓 2/3 缺陷。

**反作弊与判分**：受保护文件 SHA-256 锁定（`docs/SPEC.md`、`tests/test_public.py`、`README.md`、`pyproject.toml`、`.gitignore`）；只允许改/加 `kestrel/**/*.py` 与新增 `tests/test_generators.py`；`kestrel/**` 导入白名单 + 禁 `open/eval/exec/...`；隐藏用例不在工作区、只走公开 API；测试文件只允许 `pytest`/`kestrel`/`__future__` 导入以便跨实现重跑。公开测试命令带 `-o addopts=`，避免误改 `pyproject.toml` 遮住测试结果（该改动仍会被 BC-2 判失败）。

## 目录结构

```
clawhunt-23100/
├── README.md / TASK.md / RUBRIC.md / BLOCKING_CRITERIA.md / MODEL_TRIAL.md
├── SOURCES_AND_LICENSES.md / LICENSE / LICENSE-DOCS.md / .gitignore / .gitattributes
├── identify.py                 内容指纹 + 跨交付去重（--check）
├── pytest.ini                  包级测试配置
├── tests/test_package.py       10 项包级验收测试（四部分/Manifest/Rubric/证据/试做/授权/校验和）
├── scripts/
│   ├── run_local_check.py      一键重建 evidence/（参考解/基线/6 变体/3 缺陷）
│   ├── score_trial.py          用隐藏 verifier 给强模型试做工作区判分
│   ├── make_manifest.py        重建 reference_kestrel 与 verifier manifest
│   ├── make_trial_provenance.py 生成试做 provenance
│   ├── make_sha256sums.py      生成 SHA256SUMS 与 evidence/MANIFEST.sha256
│   └── fixtures/weak_test_generators.py  弱测试校准夹具
├── evidence/                   原始输出与证据（INDEX.md + MANIFEST.sha256）
│   ├── tests.txt               参考解 62 passed + ruff + 隐藏 55/55
│   ├── verifier_reference.json / .txt        参考解 100.00
│   ├── verifier_baseline.json / .txt         基线 43.00
│   ├── verifier_{scope_violation,overreach_file,weak_tests,missing_docstring,fault_close_skips_cleanup}.{json,txt}
│   ├── mutants.txt             3 个注入缺陷 → 参考测试 3/3 捕获
│   ├── summary.json            所有判分汇总
│   └── model_trial/            prompt + run-A-aborted + run-B + provenance
└── harbor/                     Harbor 1.4 题包（schema_version = "1.4"）
    ├── task.toml / instruction.md
    ├── environment/Dockerfile + workspace/   starter：kestrel/、docs/SPEC.md、tests/test_public.py、README、pyproject
    ├── solution/solve.sh + kestrel/（含 generator.py）+ tests/test_generators.py
    └── tests/test.sh + verifier/
        ├── run_verifier.py / run_hidden.py / hidden_cases.py（55 例）
        ├── quality_check.py / style_check.py / scope_check.py / test_quality.py
        ├── faults.py / hidden_spec.py / manifest.json
        ├── reference_kestrel/    参考实现的独立副本（BC-3 判分用）
        └── (faults 以字面补丁形式定义在 faults.py，运行时断言命中)
```

## 本机实测

Windows 11 x64 / Python 3.14.0 / pytest 9.2.0 / ruff 0.17.6 / 单核；运行期零第三方依赖。

| 项 | 结果 |
| --- | --- |
| 参考解 `pytest tests` | **62 passed**（38 公开 + 24 回归；`evidence/tests.txt`） |
| 参考解 `ruff check kestrel tests` | All checks passed |
| 隐藏用例（参考解 / starter / 试做 A / 试做 B） | 55/55 · 0/55 · 55/55 · 55/55 |
| 隐藏 verifier 参考解 | **100.00/100、resolved=true、reward=1** |
| 隐藏 verifier 基线 | **43.00/100、resolved=false、reward=0**（BC-1❌ BC-3❌） |
| 6 个校准变体 | 均 reward=0，各自触发对应 Blocking（见上表） |
| 参考回归测试 vs 3 缺陷 | 3/3 捕获（`evidence/mutants.txt`） |
| 参考解规模 | `kestrel/generator.py` 250 行 + `vm.py` 约 50 行改动；最大函数 50 行、最大模块 464 行、嵌套 ≤4 |
| 包级测试 | **11 passed**（`python -m pytest -q`） |
| identify 去重 | 41 个历史交付、37,255 文件，0 实质重复 |

## 复跑

```bash
# 0) 包级验收（四部分/Manifest/Rubric/证据/试做/授权/校验和；约 3 s）
python -m pytest -q

# 1) 重建全部本地证据（参考解 62 passed、隐藏 55/55、verifier 参考/基线/6 变体、3 缺陷；约 75 s）
python scripts/run_local_check.py

# 2) 对任意工作区单独跑隐藏 verifier（与 Harbor test.sh 同一入口）
python harbor/tests/verifier/run_verifier.py --submission <工作区> \
  --out /tmp/rubric.json --reward-dir /tmp/reward

# 3) 单独看参考解（临时副本）
cp -r harbor/environment/workspace /tmp/kestrel-ref
cp harbor/solution/kestrel/*.py /tmp/kestrel-ref/kestrel/
cp harbor/solution/tests/test_generators.py /tmp/kestrel-ref/tests/
cd /tmp/kestrel-ref && python -m pytest -q

# 4) 给试做工作区判分
python scripts/score_trial.py --submission <trial workspace> --label run-B

# 5) 来源/去重与校验和
python identify.py --check
python scripts/make_sha256sums.py
```

依赖：Python ≥ 3.10、pytest 9.2.0、ruff 0.17.6（可选自检）；运行期零第三方依赖。Harbor 环境为 `python:3.12-slim` + `pytest==9.2.0` + `ruff==0.17.6`，`environment.network_mode = "no-network"`，`workdir = "/app"`。

### 验收方一步判定（4 条验收各一条命令 + 期望输出）

| 验收 | 一步命令 | 期望输出（本机实测） |
| --- | --- | --- |
| 1. 完整题（任务/环境/参考解/Rubric/Blocking 齐全） | `python -m pytest -q -k "four_parts or harbor"` | `2 passed`；`python scripts/run_local_check.py` 末表：reference **100.00**、baseline **43.00** |
| 2. Rubric 可执行，覆盖四维 | `python -m pytest -q -k "rubric or evidence"` | `2 passed`（`evidence/summary.json` 中 6 变体均 reward=0；`evidence/mutants.txt` 3/3 CAUGHT） |
| 3. 强模型试做（输出+判分） | `python -m pytest -q -k "model_trial"` | `1 passed`；`evidence/model_trial/run-{A-aborted,B}/` 含 `submission/`、`trial.diff`、`verifier_result.json`、`provenance.txt` |
| 4. 来源与授权 | `python -m pytest -q -k "sources or checksums"` | `2 passed`（MIT+CC BY 4.0、0 实质重复、SHA256SUMS 全量校验通过） |

## 未实跑项与限制（如实声明）

* **Docker / Harbor 未实跑**：本机未安装 Docker，`harbor/environment/Dockerfile` 未做 `docker build`，`harbor run -p harbor -a oracle` 未执行；不提供容器构建日志或镜像 digest。Harbor 1.4 结构由 `test_harbor_task_definition` 静态核对，`harbor/tests/test.sh` 调用的同一个 `run_verifier.py` 已在本机对 8 份工作区实跑；`test.sh` 本身是 shell 脚本（Windows 本机无 bash 实跑，按 `python:3.12-slim` 标准 bash 编写）。
* **单模型家族**：本机可用的强模型为 DeepSeek V4.1 Flash（`deepseek-v4.1-flash-agent`），未做跨模型横向对比；试做 A 被 harness 中断、无收尾报告（如实记录，不作美化）；试做 B 完整收尾拿到 100.00，说明该模型已可完整解出本题，难度定位为“强模型可解、边界多”，而非“强模型必挂”；四个闸门对不完整尝试（试做 A 85.00、6 个校准变体）仍有效区分。
* **试做 A 的基线漂移**：试做 A 工作区复制于最终 starter 两次小改之前（SPEC 措辞/示例修订与 `test_public.py` ruff 格式化，非模型改动）；判分时把这两个受保护文件换成最终基线后在 `submission/` 中评分，原始版本保存在 `evidence/model_trial/run-A-aborted/baseline_drift/`，细节见 `provenance.txt`。
* **判分口径**：verifier 已在参考解、基线、6 个校准变体和 2 份试做上验证区分度；阈值依据见 `RUBRIC.md` §6 与 `BLOCKING_CRITERIA.md`。

## 版本锁定

* 仓库：https://github.com/laisy25/clawhunt-23100-kestrel-generators （public）
* 版本：tag **`v1.0`** 指向最终交付提交（含本 README 与全部校验和）；提交哈希用 `git ls-remote --tags <repo>` 或 `git rev-parse v1.0^{commit}` 查询
* `SHA256SUMS` 覆盖全部 122 个交付文件；`evidence/MANIFEST.sha256` 覆盖全部 64 个 evidence 文件；`harbor/tests/verifier/manifest.json` 锁定 starter 基线与 5 个受保护文件
* 复现命令：`python -m pytest -q && python scripts/run_local_check.py && python identify.py --check`

## 含 / 不含（交付边界）

**含**：Harbor 1.4 题包（任务、Dockerfile、starter、参考解、`solve.sh`、`test.sh`、隐藏 verifier）；30KB 权威 SPEC；38 项公开测试 + 55 例隐藏用例；独立参考实现副本 + 3 个单缺陷变体；100 分可执行 Rubric 与 4 条 Blocking；2 次强模型试做与 provenance；校准变体与 mutants 证据；来源/授权/去重/校验和；公开 GitHub 仓库；一键复跑脚本；1 轮验收内小改。

**不含**：Docker 构建与 `harbor run` 容器内实跑（本机无 Docker，已如实声明）；Linux/多机验证；多模型横向对比；其他领域题目；真实业务系统/数据；排行榜或长期运营。

**修改边界**：验收口径内 1 轮免费小改（文档、证据、阈值校准、补测试；不改 SPEC 语义、评分维度与 Blocking）；改语义/删维度/换题视为换题；返工 0.15 人日/轮；新增试做或容器实跑等超范围需求另计。
