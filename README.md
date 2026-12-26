# Collab Report

把 Git 提交历史和可选的 GitHub 协作记录变成一份能读的团队报告。工具输出 Markdown、HTML、JSON 或 CSV；运行时零第三方依赖，Python 3.9+ 和 Git 即可。

> **English:** Collab Report turns local Git history and optional public GitHub activity into a readable collaboration report. It runs without third-party dependencies and never grades people. Authors are listed alphabetically, and every output states its own limits.

仓库地址：<https://github.com/LGD-Haichao/collab-report>。项目报告见 [REPORT.md](REPORT.md)，版本变化见 [CHANGELOG.md](CHANGELOG.md)。

<img src="examples/sample-report.png" alt="HTML 报告预览" width="100%">

## 功能

本地 Git 分析按作者统计提交数、提交占比、增删行数、改动文件数、活跃天数和首末提交日期，并额外生成月度趋势、Conventional Commit 类型分布、顶层目录活动、文件热点和共改文件对。每个文件的行数来自 `git log --numstat`，不会把一次提交的总行数重复计入多个目录。

GitHub 集成通过公开 REST API 统计 Pull Request、评审和 Issue，包括 PR 打开与合并数量、评审次数、批准与请求修改次数、Issue 打开数量。令牌只从环境变量读取，不写进配置或报告。API 限流、网络错误和截断结果会明确报告；`--strict-github` 能让 CI 在远程数据获取失败时直接失败。

配置文件可以把同一人的多个邮箱合并成一个作者，也可以追加排除规则、设置默认 GitHub 仓库和最大 PR 扫描数。HTML 报告带月度柱状图、提交类型条形图和响应式表格，不依赖外部 JS、CSS 或图片。

## 安装

需要 Python 3.9+ 和 Git。项目暂未发布到 PyPI，从仓库安装：

```bash
python -m pip install .
```

不安装也可以直接运行：

```bash
python -m collab_report .
```

`pipx install .` 可以把它装成独立命令。安装后入口是 `collab-report`。

## 用法

```bash
collab-report . > report.md
collab-report . --format html -o report.html
collab-report . --format json -o report.json
collab-report . --format csv -o report.csv
collab-report . --github LGD-Haichao/collab-report --format html -o github-report.html
collab-report . --config collab-report.json --since 2026-01-01 --until 2026-12-31
```

默认把 Markdown 写到标准输出。`--output` 会创建父目录；传 `-` 仍然写到标准输出。

| 参数 | 作用 |
| --- | --- |
| `repo` | 仓库路径，默认 `.` |
| `--config` | JSON 配置路径；默认在仓库附近查找 `collab-report.json` 或 `.collab-report.json` |
| `--since`、`--until` | Git 日期过滤；纯日期按完整 UTC 日处理，使用 GitHub 时必须采用 ISO 日期 |
| `--format` | `markdown`（默认）、`html`、`json`、`csv` |
| `--output`、`-o` | 输出文件路径；`-` 表示标准输出 |
| `--exclude` | 追加排除的路径 glob，可重复 |
| `--no-default-excludes` | 关闭默认排除规则 |
| `--include-merges` | 统计合并提交 |
| `--github` | 读取 `OWNER/REPO` 的公开 PR、评审和 Issue |
| `--no-github` | 即使配置了 `github_repo` 也不访问 GitHub |
| `--top` | 目录和文件热点的最大条数，默认 10 |
| `--co-change-limit` | 共改文件对的最大条数，默认 10 |
| `--max-pulls` | 最多检查多少个 PR，默认取配置值或 50 |
| `--strict-github` | GitHub 获取失败或结果被截断时返回退出码 3，不写部分报告 |
| `--redact-emails` | 隐藏 Git 作者邮箱；分析数据使用稳定的短哈希区分身份 |
| `--version` | 显示版本 |

`--since`/`--until` 按 Git 的 committer date 过滤；报告里表格的 First、Last 和活跃天用 author date。rebase 或 cherry-pick 之后，两者可能不同。纯 `YYYY-MM-DD` 会归一化为完整 UTC 日，带时间的值保留原时间。使用 `--github` 时日期必须采用 `YYYY-MM-DD` 或带时间的 ISO 格式；相对日期只用于本地 Git，需要同时禁用 GitHub。GitHub 的日期过滤按 PR 或 Issue 的 `created_at` 计算，评审只统计已选中 PR 的评审。

## 配置

配置文件是 JSON。模板见 [examples/collab-report.json](examples/collab-report.json)。

```json
{
  "excludes": ["generated/*"],
  "include_merges": false,
  "authors": [
    {
      "name": "Alice",
      "emails": ["alice@example.com", "alice@work.example.com"]
    }
  ],
  "github_repo": "owner/repo",
  "github_token_env": "GITHUB_TOKEN",
  "max_pulls": 50
}
```

`authors` 按邮箱大小写不敏感匹配，第一个邮箱作为规范邮箱；未匹配的身份保持原样。未知字段、重复邮箱、空名称和非法 `owner/repo` 会报配置错误。令牌通过 `github_token_env` 指定的环境变量读取：

```powershell
$env:GITHUB_TOKEN = "你的令牌"
collab-report . --github owner/repo --strict-github
```

公开仓库可以不带令牌，但未认证请求的限流额度更低。不要把令牌提交到仓库。

报告默认包含完整 Git 作者邮箱。需要跨团队分享时，加 `--redact-emails`；作者表显示 `[redacted]`，按月、目录和文件统计使用稳定的短哈希区分不同身份，原始邮箱不会进入 Markdown、HTML、JSON 或 CSV。

## 指标口径

四种格式的示例分别是 [Markdown](examples/sample-report.md)、[HTML](examples/sample-report.html)、[JSON](examples/sample-report.json) 和 [CSV](examples/sample-report.csv)。HTML 可以直接用浏览器打开。示例仓库里的 Alice、Bob 和 GitHub 用户都是合成数据，不是真实贡献排名。

| 字段 | 口径 |
| --- | --- |
| Commits | 统计范围内、未被排除的非合并提交数 |
| Share | 该作者的提交数占全部提交数的比例 |
| Insertions/Deletions | `git log --numstat` 的行数；锁文件和构建产物默认排除，二进制文件计 0 行 |
| Files | 该作者修改过的唯一文件路径数，包含二进制文件 |
| Active days | 有提交的不同 author date 数，不是工作时长 |
| First/Last | 该作者第一条、最后一条提交的 author date |
| Directories | 顶层目录；根目录文件归入 `(root)`；一次提交在同一目录只计一次 |
| Commit types | 解析 `feat`、`fix`、`docs` 等 Conventional Commit 前缀，支持 scope 和 `!`；无法识别时归入 `other` |
| Monthly | 按 author date 的 `YYYY-MM` 分桶 |
| Hotspots | 按文件聚合提交数、作者数、增删行和最后修改日期，按提交数、churn、路径排序 |
| Co-change pairs | 同一次提交中一起出现的文件对，按共同提交数排序 |
| GitHub PRs/reviews/issues | 来自公开 REST API；PR 和 Issue 按创建日期过滤，评审只覆盖被扫描的 PR |

报告开头有一段 `Read this first` 提示，结尾有 Notes，提醒读者这些数字不能替代代码评审和任务记录。JSON 使用 `schema_version: 2.0`；CSV 用 `section` 区分作者、目录、提交类型、月份、文件、共改文件、GitHub 汇总、GitHub 用户和警告/错误行，并为 PR、评审、批准、请求修改、Issue 和获取时间保留独立数值列。

## 默认排除

默认排除 `package-lock.json`、`pnpm-lock.yaml`、`yarn.lock`、`*.lock`、`*.min.js`、`*.min.css`、`*.map`、`dist/*`、`build/*`、`vendor/*`、`node_modules/*`。配置和 `--exclude` 会在默认规则上追加，想完全自定义就加 `--no-default-excludes`。

## 限制

作者身份来自 Git 的 author name 和 email；配置别名可以合并邮箱，但工具不会自动判断两个身份是否属于同一个人。`Co-authored-by` 不会被合并。合并提交默认不统计，压缩合并只算一个提交。结对编程、代码评审、需求拆分和设计讨论不在提交历史里。

GitHub 集成只读公开 REST API，不读取 GraphQL、检查套件、讨论区或私有仓库。PR 先按创建日期过滤，再应用默认 50 个的 `max_pulls` 上限；Issue 不受这个上限影响。每个列表最多 5 页，达到上限会写 warning。PR 的 open/merged/closed 是这些 PR 的当前状态，不是区间内发生的事件；评审统计选中 PR 的全部评审，不按评审日期过滤。评审按“每位评审人在每个 PR 的每种状态最多计一次”去重，因此同一人多次 `COMMENTED` 只算一条，`PENDING` 不计入已提交评审。已删除账号的评审和 Issue 仍计入仓库总数，只是没有用户行。

重命名记录归入新路径，纯重命名保持 0 插入和 0 删除，不会凭空产生 churn。一次提交改动超过 200 个文件时，工具跳过该提交的共改文件对分析并写入警告，避免组合数量导致内存暴涨。格式化、生成代码和 AI 生成的改动会让行数失真，默认排除只能减轻问题。

Git 输出按 UTF-8 解码，无法解码的文件名字节会替换成 U+FFFD；极端情况下不同非 UTF-8 文件名可能合并。需要处理这类仓库时，建议先统一文件名编码。

0.2.0 没有 Web UI、跨仓库对比、代码归属分析、GitLab 集成和发布到 PyPI。

## 开发与测试

```bash
python -m pip install -e .
python -m unittest discover -s tests -t . -v
python examples/make_demo.py
```

测试覆盖 Git 解析、逐文件行数、日期过滤、默认排除、合并提交、空仓库、作者别名、目录与提交类型、月度趋势、文件热点、共改文件、四种输出、GitHub 分页与限流、CLI 错误路径。CI 配置为在 Python 3.9–3.12 上运行同一套测试。

## 后续方向

下一版优先做 GitLab 集成和跨仓库/跨周期对比，再考虑 Web UI、代码归属和 PyPI 发布。0.2.0 的目标是把本地提交、远程协作和仓库结构放在同一份可核对、口径明确的报告里。

## 许可证

MIT。Issue 和 PR 都欢迎；改代码前先跑上面的测试。
