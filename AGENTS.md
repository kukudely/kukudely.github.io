# 项目协作守则

## 中文写作

- 避免使用“不是……而是……”句式，包括含义相同的变体。
- 需要表达对比或纠正时，直接陈述结论，再补充原因或差异。
- 本规则适用于文章、文档、界面文案、注释及面向用户的说明。

## GitHub 提交身份

- 本仓库使用 GitHub 账号 `kukudely` 提交，作者和提交者都应使用该账号对应的身份。
- 使用仓库级配置：`user.name=kukudely`、`user.email=344776209@qq.com`。该邮箱已核实关联 GitHub 账号；避免继承全局配置中的公司身份，不修改其他仓库的配置。
- 每次提交前检查 `git var GIT_AUTHOR_IDENT` 和 `git var GIT_COMMITTER_IDENT`。GitHub 登录账号与 Git 提交作者分别核对。

## 知识星图维护

- 首页知识星图由 `data/knowledge_map.json` 驱动，节点与连线由 AI 通读全站已发布文章归纳生成，摆脱单一标签限制；缺少该数据文件时，模板自动回退到标签星图。
- 新增、修改或删除文章时，同步通读 `content/posts/` 下全部已发布文章，结合全文、标题、章节与摘要重新评估并更新 `data/knowledge_map.json`；排除草稿、未来日期文章及其他非文章页面。
- 全量梳理知识方向与跨主题脉络，保持各领域均衡呈现。不得仅围绕最新文章挑选主题，或为最新文章固定预留节点。
- 六个节点是首页紧凑展示目标；文章方向自然扩展且需要更多节点时，按内容结构增加节点，布局会自动扩展。每篇已发布文章至少归属一个节点；若某篇新文章尚未录入数据文件，模板会保留其直达兜底节点。
- 每个节点应有简短中文标题（建议 4–7 字以兼顾移动端可读性）、一句话主题摘要及对应文章 slug 列表，并通过 Content Adapter 自动生成 `/topics/<id>/` 主题页，同时保留 `/topics/` 全部主题入口。
- 连线须反映文章内容之间真实的知识关联，并在 `reason` 与 `evidence_posts` 中写明依据；不得添加缺乏文章依据的牵强连线。
- 每次更新后运行 `python scripts/validate_knowledge_map.py`、`hugo --minify` 与 `python -m unittest discover -s tests`，核对文章总数、100% 主题覆盖、节点链接、连线及桌面/移动端可读性。

## 刷题练习模板

- `leetcode/` 目录在远程仓库保留空白练习模板与测试用例，本地刷题填写的代码（`leetcode/hot100/*/solution.go` 与 `types.go`）默认忽略，不纳入常规提交。
- 新环境克隆仓库后，可执行 `git ls-files 'leetcode/hot100/*/solution.go' 'leetcode/hot100/*/types.go' | xargs git update-index --skip-worktree`（PowerShell 下用 `ForEach-Object { git update-index --skip-worktree -- $_ }`）在本地屏蔽练习改动。
- 仅在明确需要调整模板骨架本身时，临时通过 `--no-skip-worktree` 取消标记后再提交。
