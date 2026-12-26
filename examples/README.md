# 示例

`sample-report.md`、`sample-report.html`、`sample-report.json` 和 `sample-report.csv` 由 `python examples/make_demo.py` 从合成仓库生成。`sample-report.png` 是 HTML 报告在 Chrome 无头模式下的截图。作者 Alice、Bob 和 GitHub 用户 alice、bob 都是合成数据，脚本不会发起网络请求。

示例仓库故意放了锁文件和二进制文件，用来展示默认排除和二进制统计；提交信息使用 Conventional Commits 前缀，用来展示提交类型分析。HTML 包含月度趋势图、提交类型条形图、目录、文件热点、共改文件和 GitHub 协作表格。

`collab-report.json` 是配置模板，展示了额外排除规则和作者别名。把 `github_repo` 改成 `owner/repo` 后，CLI 会读取 `GITHUB_TOKEN` 环境变量；不要把令牌写进配置文件。
