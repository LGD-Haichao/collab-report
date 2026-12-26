# Collab Report

把 Git 提交历史变成一份能读的团队贡献报告。工具读本地仓库，输出 Markdown、HTML 或 JSON；不联网，不需要访问令牌，运行时零依赖，Python 3.9+ 和 Git 即可。

> **English:** Collab Report turns a local Git repository into a readable contribution report in Markdown, HTML, or JSON. It has no runtime dependencies and never sends repository data anywhere. Authors are listed alphabetically, and the report states its own limits.

仓库地址：<https://github.com/LGD-Haichao/collab-report>。项目报告见 [REPORT.md](REPORT.md)。

## 用途

课程项目、比赛和小团队经常要说明成员各自做了什么。`git shortlog -sn` 只有提交数，锁文件、格式化和构建产物很容易把数字弄歪；这个工具把提交、文件、活跃天数和二进制文件分开统计，同时明确作者按字母序排列，不做人员排名。报告里的数字是活动证据，用来和代码评审、任务分配、设计讨论一起看。

它只读本地 Git 历史，不读取 GitHub、GitLab 的合并请求和评审记录，也不判断代码归属。这些数据需要平台 API，超出 0.1.0 的范围。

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

下面是最常用的四种调用方式。

```bash
collab-report . > report.md
collab-report . --format html -o report.html
collab-report /path/to/repo --since 2024-01-01 --until 2024-06-30 --format json
collab-report . --exclude "*.snap" --exclude "fixtures/*"
```

默认把 Markdown 写到标准输出。`--output` 会创建父目录；传 `-` 仍然写到标准输出。

| 参数 | 作用 |
| --- | --- |
| `repo` | 仓库路径，默认 `.` |
| `--since`、`--until` | 传给 `git log --since`、`git log --until` 的提交日期过滤；Git 用 committer date 过滤 |
| `--format` | `markdown`（默认）、`html`、`json` |
| `--output`、`-o` | 输出文件路径；`-` 表示标准输出 |
| `--exclude` | 追加排除的路径 glob，可重复 |
| `--no-default-excludes` | 关闭默认排除规则 |
| `--include-merges` | 统计合并提交 |
| `--version` | 显示版本 |

`--since`/`--until` 的日期按 Git 的 committer date 过滤；报告里表格的 First、Last 和活跃天用 author date。rebase 或 cherry-pick 之后，两者可能不同。

## 指标口径

报告里的字段按下面的口径计算；示例见 [Markdown](examples/sample-report.md)、[HTML](examples/sample-report.html)、[JSON](examples/sample-report.json)。HTML 可以直接用浏览器打开。示例仓库里的 Alice、Bob 是合成数据，不是真实贡献排名。

| 字段 | 口径 |
| --- | --- |
| Commits | 统计范围内、未被排除的非合并提交数 |
| Share | 该作者的提交数占全部提交数的比例 |
| Insertions/Deletions | `git log --numstat` 的行数；锁文件和构建产物默认排除，二进制文件计 0 行 |
| Files | 该作者修改过的唯一文件路径数，包含二进制文件 |
| Active days | 有提交的不同 author date 数，不是工作时长 |
| First/Last | 该作者第一条、最后一条提交的 author date |
| Authors | 按显示名排序，不按贡献大小排序 |

报告开头有一段 `Read this first` 提示，结尾有 Notes，提醒读者这些数字不能替代代码评审和任务记录。JSON 带 `schema_version`，目前是 `1.0`。

## 默认排除

默认排除 `package-lock.json`、`pnpm-lock.yaml`、`yarn.lock`、`*.lock`、`*.min.js`、`*.min.css`、`*.map`、`dist/*`、`build/*`、`vendor/*`、`node_modules/*`。加 `--exclude` 会在默认规则上追加，想完全自定义就同时加 `--no-default-excludes`。

## 限制

作者身份只来自 Git 的 author name 和 email，同一个人换邮箱会显示成两个作者，共同作者（`Co-authored-by`）不会被合并。合并提交默认不统计，压缩合并只算一个提交。结对编程、代码评审、需求拆分和设计讨论不在提交历史里，工具看不到。格式化、生成代码和 AI 生成的改动会让行数失真，默认排除锁文件和构建目录只能减轻问题。

0.1.0 只做本地 Git 解析和三种输出；合并请求、评审记录、Issue 关联、作者别名合并、按目录统计和代码归属分析都还没做。

## 开发与测试

测试只需要 Python 和 Git。

```bash
python -m pip install -e .
python -m unittest discover -s tests -t . -v
```

测试覆盖提交解析、日期过滤、默认排除、合并提交、空仓库、按邮箱聚合作者、Markdown/HTML/JSON 输出和 CLI 错误路径。CI 配置为在 Python 3.9–3.12 上跑同一套测试。示例由 `examples/make_demo.py` 从合成仓库重新生成。

## 许可证

MIT。Issue 和 PR 都欢迎；改代码前先跑上面的测试。
