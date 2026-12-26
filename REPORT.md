# Collab Report 项目报告

| 项目 | 内容 |
| --- | --- |
| 仓库地址 | https://github.com/LGD-Haichao/collab-report |
| 作者 | LGD-Haichao（GitHub） |
| 开发规模 | 1 人，约 3 小时 |
| 报告日期 | 2026-12-26 |
| 许可证 | MIT |
| 技术栈 | Python 3.9+、Git、GitHub Actions |

## 项目概述

Collab Report 是一个读取本地 Git 历史的命令行工具，输出 Markdown、HTML 或 JSON 格式的团队贡献报告。它面向课程项目、比赛和小团队，统计每位作者的提交数、提交占比、增删行数、改动文件数、活跃天数和首末提交日期；报告开头明确说明这些数字不代表贡献，作者按显示名字母序排列，不做人员排名。

项目是 0.1.0 版本，1 个人约 3 小时完成，运行时零外部依赖，安装后入口为 `collab-report`。选择这个题目是因为课程项目和小团队经常要说明分工，而 `git shortlog -sn` 只有提交数，锁文件、格式化和构建产物很容易把数字弄歪。

## 需求与功能

工具只读本地 Git 历史，不联网，不需要访问令牌。它不判断贡献质量，也不做人员排名；它把 Git 历史整理成可核对的证据，供代码评审、任务分配和设计讨论参考。

工具按作者统计提交数、提交占比、插入/删除行数、改动文件数、二进制文件数、活跃天数和首末提交日期。锁文件、压缩后的 JS/CSS、source map、`dist/`、`build/`、`vendor/` 和 `node_modules/` 默认排除，合并提交也默认排除，可用 `--include-merges` 打开。

输出支持 Markdown、HTML 和 JSON，HTML 使用内联 CSS，不依赖外部资源；命令行接受 `--since`、`--until`、`--exclude`、`--no-default-excludes` 和 `--output`。作者按显示名字母序排列，报告带“Read this first”提示和限制说明；JSON 带 `schema_version`，当前为 `1.0`。

## 技术方案

实现只使用 Python 标准库。[gitlog.py](collab_report/gitlog.py) 调用 `git log --numstat`，按 `\x1e` 和 `\x1f` 分隔提交记录，解析作者、日期、提交说明和文件增删行；按小写邮箱聚合作者，用 `dataclasses` 保存提交和作者统计，`fnmatch` 做路径排除。[render.py](collab_report/render.py) 负责 Markdown、HTML 和 JSON 渲染，所有动态文本经过 HTML 转义。[cli.py](collab_report/cli.py) 提供命令行参数和错误处理。

作者身份来自 Git 的 author name 和 email；同一个人使用多个邮箱会显示成多个作者。合并提交默认不统计，压缩合并算一个提交。二进制文件计入改动文件数，行数计 0。合并请求、评审记录和 Issue 关联需要平台 API，不在 0.1.0 范围内。

## 验证结果

18 个单元测试覆盖提交解析、日期过滤、默认排除、合并提交、空仓库、按邮箱聚合、Markdown/HTML/JSON 输出和 CLI 错误路径，在 Python 3.11 与 3.12 上通过。在 Python 3.11 上构建 wheel，安装后 `collab-report --version` 输出 `0.1.0`。示例报告由 [make_demo.py](examples/make_demo.py) 从合成仓库生成。仓库在 GitHub，保留了初始实现提交和文档/报告更新提交；GitHub Actions 配置为在 Python 3.9–3.12 上运行同一套测试。

## 限制与后续

0.1.0 只看本地 Git 历史，不读取 GitHub/GitLab 的合并请求、评审和 Issue；不合并同一人的多个邮箱，也不解析 `Co-authored-by`；结对编程、代码评审、需求拆分和设计讨论不在提交历史里；格式化、生成代码和 AI 生成的改动会让行数失真，默认排除只能减轻问题；工具没有 Web UI、按目录统计和作者别名配置。下一步优先补 GitHub/GitLab API 和作者别名，再考虑按目录统计、CSV 导出、中文报告和 Web 预览。

## 开发过程

开发先确定小切口：做一个零依赖、可本地运行的 Git 贡献报告工具，避免做通用商城或管理系统。接着实现解析层，用 `git log --numstat` 读取提交和文件行数，默认排除锁文件与构建产物；然后实现渲染层，输出 Markdown 表格、带内联 CSS 的 HTML 和稳定的 JSON schema；再补 CLI 的仓库路径、日期过滤、输出格式、排除规则和错误码。最后用临时 Git 仓库构造多作者、锁文件、二进制文件和合并提交，跑通 18 个用例，并补 README、示例、MIT 许可证和 GitHub Actions。

## 结论

0.1.0 是一个可用的最小版本：一条命令就能把仓库历史变成可读的贡献报告，同时把“数字不代表贡献”写进报告本身。下一步优先补平台 API 和作者别名，这两项最能提高在真实团队里的可用性。
